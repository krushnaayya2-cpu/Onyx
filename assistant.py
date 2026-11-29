"""The assistant loop: wake word -> listen -> think -> tool -> speak.

Threads:
- voice: reads the mic, finds utterances, checks the wake word, queues commands
- worker: takes commands (spoken or typed) one at a time and handles them
The orb runs on the main thread and only reads `state`.
"""
from __future__ import annotations

import logging
import queue
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import config
import intents
import phrases
import tools
from brain import Brain, BrainError
from state import State
from voice.mic import MicError, Microphone
from voice.tts import Speaker
from voice.vad import Segmenter, calibrate_threshold
from voice.wake import match_wake

log = logging.getLogger("onyx")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


@dataclass
class Command:
    text: str
    lang: str
    source: str  # "voice" | "text"


def guess_lang(text: str) -> str:
    """For typed text: Devanagari -> Hindi (the model tells Marathi apart)."""
    return "hi" if _DEVANAGARI.search(text) else "en"


class Assistant:
    def __init__(self, state: State, speaker: Speaker, brain: Brain,
                 transcriber=None, mic: Optional[Microphone] = None, detector=None,
                 printer: Callable[[str], None] = print):
        self.state = state
        self.speaker = speaker
        self.brain = brain
        self.stt = transcriber
        self.mic = mic
        self.detector = detector  # openWakeWord or None (= text match)
        self.printer = printer
        self.commands: "queue.Queue[Command]" = queue.Queue()
        self.busy = threading.Event()
        self.last_lang = config.DEFAULT_LANG
        self.voice_ok = False
        self.voice_ready = threading.Event()  # set once the mic is calibrated

    # --- entry points --------------------------------------------------------
    def submit(self, text: str, lang: Optional[str] = None, source: str = "text") -> None:
        text = text.strip()
        if text:
            self.busy.set()
            self.commands.put(Command(text, lang or guess_lang(text), source))

    def worker_loop(self) -> None:
        while self.state.running:
            try:
                cmd = self.commands.get(timeout=0.3)
            except queue.Empty:
                continue
            try:
                self.handle(cmd)
            except Exception:
                log.exception("command failed: %s", cmd.text)
                self._speak(phrases.say("error", cmd.lang), cmd.lang)
            finally:
                self.speaker.wait(timeout=60)
                if self.mic:
                    self.mic.flush()  # drop anything heard while we were busy
                if self.state.mode != "listening":
                    self.state.set_mode("idle")
                if self.commands.empty():
                    self.busy.clear()

    # --- handling one command --------------------------------------------------
    def handle(self, cmd: Command) -> None:
        text, lang = cmd.text, cmd.lang
        if cmd.source == "text":
            wm = match_wake(text)  # "onyx open notepad" typed works too
            if wm.matched:
                text = wm.command
        log.info("command [%s/%s]: %s", cmd.source, lang, text)
        if cmd.source == "voice":
            self.printer(f"You: {text}")
        if not text:
            self._speak(phrases.say("yes", lang), lang)
            return
        self.state.set_mode("thinking")

        if config.QUICK_INTENTS:
            intent = intents.match(text, lang)
            if intent:
                self.last_lang = intent.lang
                # Launching takes milliseconds, so do it first and then say how it went.
                result = tools.run_tool(intent.tool, intent.args)
                if result and not result.ok:
                    self._speak(intents.fail_reply(intent.args.get("name", ""), intent.lang), intent.lang)
                    self.printer(f"  ({result.message})")
                else:
                    self._speak(intent.reply, intent.lang)
                return

        reply_lang = lang
        try:
            reply = None
            for kind, value in self.brain.think(text, lang):
                if kind == "sentence":
                    sentence, slang = value
                    if slang in config.LANGUAGES:
                        reply_lang = slang
                    self._speak(sentence, reply_lang)
                elif kind == "reply":
                    reply = value
        except BrainError as e:
            log.warning("brain: %s", e)
            self.printer(f"  ({e})")
            self._speak(phrases.say(e.code, lang), lang)
            return

        if reply is None:
            return
        reply_lang = reply.lang or reply_lang
        self.last_lang = reply_lang
        result = tools.run_tool(reply.tool, reply.args)
        if result and not result.ok:
            self.printer(f"  ({result.message})")
            self._speak(phrases.say("tool_failed", reply_lang), reply_lang)

    def _speak(self, text: str, lang: str) -> None:
        self.speaker.say(text, lang if lang in config.VOICES else config.DEFAULT_LANG)

    # --- voice ----------------------------------------------------------------
    def start_mic(self) -> bool:
        if self.mic is None:
            return False
        try:
            self.mic.start()
        except MicError as e:
            log.warning("%s", e)
            self.voice_ok = False
            return False
        self.voice_ok = True
        return True

    def calibrate(self) -> Segmenter:
        frames = self.mic.record(config.CALIBRATE_SECONDS)
        floor, threshold = calibrate_threshold(frames)
        log.info("mic calibrated: noise %.4f, threshold %.4f (%d frames)", floor, threshold, len(frames))
        return Segmenter(floor)

    def voice_loop(self) -> None:
        seg = self.calibrate()
        self.voice_ready.set()
        awaiting_until = 0.0  # >now: the next utterance is a command (no wake word needed)
        last_frame = time.monotonic()
        while self.state.running:
            frame = self.mic.read(timeout=0.5)
            now = time.monotonic()
            if frame is None:
                # No audio for a while although the mic should be open: device lost.
                if self.state.mic_open() and not self.busy.is_set() and now - last_frame > 5:
                    self._recover_mic()
                    last_frame = time.monotonic()
                continue
            last_frame = now
            if self.state.paused or self.busy.is_set():
                seg.reset()
                continue

            awaiting = now < awaiting_until
            if self.detector is not None and not awaiting and self.detector.feed(frame):
                log.info("wake word (openWakeWord)")
                awaiting_until = now + config.COMMAND_TIMEOUT
                self.state.set_mode("listening")
                seg.reset()
                continue

            utterance = seg.feed(frame)
            if seg.in_speech and (awaiting or self.detector is None):
                self.state.set_mode("listening")
                self.state.level = seg.level01()
            elif self.state.mode == "listening" and not awaiting:
                self.state.set_mode("idle")
            if awaiting and not seg.in_speech:
                self.state.level *= 0.8  # decay

            if utterance is None:
                continue
            if self.detector is not None and not awaiting:
                continue  # openWakeWord mode: random speech is never transcribed

            if awaiting:
                self.state.set_mode("thinking")
            try:
                tr = self.stt.transcribe(utterance)
            except Exception:
                log.exception("transcription failed")
                self.state.set_mode("idle")
                continue
            log.info("heard [%s %.2f, %.2fs]: %s", tr.lang, tr.lang_prob, tr.seconds, tr.text)

            if awaiting:
                awaiting_until = 0.0
                if tr.text:
                    wm = match_wake(tr.text)  # "Onyx ... open notepad" after a bare "Onyx"
                    self.submit(wm.command if wm.matched else tr.text, tr.lang, "voice")
                else:
                    self.state.set_mode("idle")
                continue

            wm = match_wake(tr.text)
            if not wm.matched:
                self.state.set_mode("idle")
                continue
            if wm.command:
                self.submit(wm.command, tr.lang, "voice")
            else:
                # Bare "Onyx": wait for the command.
                awaiting_until = time.monotonic() + config.COMMAND_TIMEOUT
                self.state.set_mode("listening")

    def _recover_mic(self) -> None:
        log.warning("microphone stopped sending audio; reopening")
        self.mic.stop()
        try:
            self.mic.start()
            log.info("microphone recovered")
        except MicError as e:
            log.warning("microphone still unavailable: %s", e)
            time.sleep(2)
