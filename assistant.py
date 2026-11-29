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
from answers import is_yes
from brain import Brain, BrainError
from tools import TOOLS, run_tool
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
        self.expecting_answer = threading.Event()  # a yes/no question is waiting
        self.answers: "queue.Queue[str]" = queue.Queue()

    # --- entry points --------------------------------------------------------
    def submit(self, text: str, lang: Optional[str] = None, source: str = "text") -> None:
        text = text.strip()
        if text and self.expecting_answer.is_set():
            self.answers.put(text)  # the reply to "Should I...? yes or no"
            return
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
                self._quick(intent)
                return
        self._agent(text, lang)

    def _quick(self, intent: "intents.Intent") -> None:
        """Run a matched everyday command; most take milliseconds, so act first, then talk."""
        self.last_lang = intent.lang
        result = run_tool(intent.tool, intent.args, confirm=self.confirm)
        if result and not result.ok:
            self.printer(f"  ({result.message})")
            self._speak(intents.fail_reply(intent), intent.lang)
            return
        reply = intent.success_reply(result.data if result else None)
        if reply:
            self._speak(reply, intent.lang)

    def _agent(self, text: str, lang: str) -> None:
        """Ask the brain; run the tool it picks; show it info/failures so it can answer or continue."""
        reply = self._think(text, lang)
        steps = 0
        while reply is not None and reply.tool:
            lang = reply.lang or lang
            self.last_lang = lang
            result = run_tool(reply.tool, reply.args, confirm=self.confirm)
            if result is None:
                return
            if not result.ok:
                self.printer(f"  ({result.message})")
            if result.message.startswith("cancelled"):
                self._speak(phrases.say("cancelled", lang), lang)
                return
            tool = TOOLS.get(reply.tool)
            needs_followup = (not result.ok) or (tool is not None and tool.info) or reply.more
            steps += 1
            if not needs_followup:
                return
            if steps >= config.MAX_TOOL_STEPS:
                if not result.ok:
                    self._speak(phrases.say("tool_failed", lang), lang)
                return
            reply = self._think("", lang, (reply.tool, result.ok, result.message))

    def _think(self, text: str, lang: str, tool_result=None):
        """Stream one brain reply, speaking sentences as they arrive. None on error."""
        self.state.set_mode("thinking")
        reply_lang, reply = lang, None
        try:
            for kind, value in self.brain.think(text, lang, tool_result=tool_result):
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
            return None
        if reply is not None:
            reply.lang = reply.lang or reply_lang
        return reply

    # --- confirmation -------------------------------------------------------------
    def confirm(self, tool, args: dict, english: str) -> bool:
        """Ask aloud and wait for a spoken (or typed) yes. Unclear or silent = no."""
        lang = self.last_lang
        question = phrases.confirm_question(tool.name, args, english, lang)
        while not self.answers.empty():
            self.answers.get_nowait()
        self.expecting_answer.set()
        try:
            self._speak(question, lang)
            self.speaker.wait(timeout=30)
            if self.mic:
                self.mic.flush()
            self.state.set_mode("listening")
            try:
                answer = self.answers.get(timeout=config.CONFIRM_TIMEOUT)
            except queue.Empty:
                answer = None
        finally:
            self.expecting_answer.clear()
        ok = is_yes(answer)
        log.info("confirm %s(%s): answer=%r -> %s", tool.name, args, answer, "yes" if ok else "no")
        self.state.set_mode("thinking")
        return ok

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
            answering = self.expecting_answer.is_set()
            if self.state.paused or (self.busy.is_set() and not answering):
                seg.reset()
                continue

            awaiting = now < awaiting_until or answering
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

            if answering:
                self.answers.put(tr.text)  # yes/no for confirm(); no wake word needed
                continue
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
