"""Text to speech: edge-tts voices, decoded with miniaudio, played with sounddevice.

Speaker runs two worker threads (synthesize -> play) so sentence 2 is being
synthesized while sentence 1 plays. While anything is queued or playing,
state.speaking is True and the mic drops its input (no echo loops).
"""
from __future__ import annotations

import asyncio
import logging
import queue
import re
import threading
import time
from typing import Callable, Optional

import numpy as np

import config
from state import State

log = logging.getLogger("onyx.tts")


class TTSError(RuntimeError):
    pass


def clean_for_speech(text: str, lang: str = "en") -> str:
    """Never read out URLs, code, markdown or long lists (see voice/speakable.py)."""
    from voice.speakable import make_speakable
    return make_speakable(text, lang)


class ChainSynth:
    """Online voices first; if they fail (no internet), offline ones for a while.

    The online voice is retried every OFFLINE_RETRY_SECONDS so it comes back by itself.
    """

    def __init__(self, online=None, offline=None):
        self.online = online if online is not None else EdgeSynth()
        if offline is None:
            from voice.offline_tts import PiperSynth, SapiSynth
            offline = [PiperSynth(), SapiSynth()]
        self.offline = offline
        self._offline_until = 0.0
        self.last_used = ""

    def synthesize(self, text: str, lang: str):
        errors = []
        if time.monotonic() >= self._offline_until:
            try:
                out = self.online.synthesize(text, lang)
                if self.last_used and self.last_used != "online":
                    log.warning("online voice is back")
                self.last_used = "online"
                return out
            except Exception as e:
                errors.append(str(e))
                self._offline_until = time.monotonic() + config.OFFLINE_RETRY_SECONDS
                log.warning("online voice unavailable (%s); using the offline voice", e)
        for synth in self.offline:
            try:
                out = synth.synthesize(text, lang)
                self.last_used = type(synth).__name__
                return out
            except Exception as e:
                errors.append(str(e))
        raise TTSError("no voice available: " + "; ".join(errors))


class EdgeSynth:
    """Online neural voices (needs internet)."""

    def synthesize(self, text: str, lang: str) -> tuple[np.ndarray, int]:
        import edge_tts
        import miniaudio

        voice = config.VOICES.get(lang, config.VOICES[config.DEFAULT_LANG])

        async def fetch() -> bytes:
            data = bytearray()
            comm = edge_tts.Communicate(text, voice, rate=config.TTS_RATE)
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    data.extend(chunk["data"])
            return bytes(data)

        try:
            mp3 = asyncio.run(asyncio.wait_for(fetch(), config.TTS_TIMEOUT))
        except Exception as e:
            raise TTSError(f"edge-tts failed: {e}") from e
        if not mp3:
            raise TTSError("edge-tts returned no audio")
        sr = 24000
        decoded = miniaudio.decode(mp3, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=sr)
        return np.frombuffer(decoded.samples, dtype=np.int16), sr


class SoundOut:
    """Plays int16 mono audio in small blocks so it can report loudness and stop."""

    BLOCK = 1024

    def play(self, pcm: np.ndarray, sr: int, on_level: Callable[[float], None], stop: threading.Event) -> None:
        try:
            import sounddevice as sd
            with sd.OutputStream(samplerate=sr, channels=1, dtype="int16") as out:
                for i in range(0, len(pcm), self.BLOCK):
                    if stop.is_set():
                        break
                    block = pcm[i:i + self.BLOCK]
                    on_level(float(np.sqrt(np.mean((block / 32768.0) ** 2))) if len(block) else 0.0)
                    out.write(block.reshape(-1, 1))
        except Exception as e:
            raise TTSError(f"audio output failed: {e}") from e


class Speaker:
    def __init__(self, state: State, synth=None, out=None, printer: Callable[[str], None] = print):
        self.state = state
        self.synth = synth or ChainSynth()
        self.out = out or SoundOut()
        self.printer = printer
        self._synth_q: "queue.Queue[Optional[tuple[str, str]]]" = queue.Queue()
        self._play_q: "queue.Queue[Optional[tuple[np.ndarray, int]]]" = queue.Queue(maxsize=3)
        self._pending = 0
        self._cv = threading.Condition()
        self._stop = threading.Event()
        self.failures = 0
        self.voice_down = False
        threading.Thread(target=self._synth_worker, name="tts-synth", daemon=True).start()
        threading.Thread(target=self._play_worker, name="tts-play", daemon=True).start()

    # --- public -----------------------------------------------------------
    def say(self, text: str, lang: str) -> None:
        spoken = clean_for_speech(text, lang)
        if not spoken:
            return
        self.printer(f"Onyx: {spoken if spoken == text.strip() else text.strip()}")
        log.info("said: %s", spoken[:300])
        # Each sentence in the voice of its own language ("Pune is in Maharashtra." in a
        # Hindi reply gets the English voice); one piece if the whole reply is one language.
        from voice.language import script_lang, sentences
        parts = [(s, script_lang(s, lang)) for s in sentences(spoken)] or [(spoken, lang)]
        if len({l for _, l in parts}) == 1:
            parts = [(spoken, parts[0][1])]
        for piece, plang in parts:
            with self._cv:
                self._pending += 1
                self.state.speaking = True
            self._synth_q.put((piece, plang))

    def chime(self) -> None:
        """A short two-note tone (before reminders and alarms)."""
        sr = 24000
        notes = []
        for freq, dur in ((880, 0.12), (1320, 0.2)):
            t = np.arange(int(sr * dur)) / sr
            env = np.minimum(1, np.minimum(t / 0.01, (dur - t) / 0.05))
            notes.append(0.35 * np.sin(2 * np.pi * freq * t) * env)
        pcm = (np.concatenate(notes) * 32767).astype(np.int16)
        with self._cv:
            self._pending += 1
            self.state.speaking = True
        self._play_q.put((pcm, sr))

    def wait(self, timeout: Optional[float] = None) -> bool:
        """Block until everything queued has been spoken."""
        end = None if timeout is None else time.monotonic() + timeout
        with self._cv:
            while self._pending > 0:
                left = None if end is None else end - time.monotonic()
                if left is not None and left <= 0:
                    return False
                self._cv.wait(left)
        return True

    def stop(self) -> None:
        """Cut speech off now (kill switch / interruption)."""
        self._stop.set()
        for q in (self._synth_q, self._play_q):
            while True:
                try:
                    q.get_nowait()
                    self._done_one()
                except queue.Empty:
                    break

    # --- workers ----------------------------------------------------------
    def _done_one(self) -> None:
        with self._cv:
            self._pending = max(0, self._pending - 1)
            if self._pending == 0:
                self.state.speaking = False
                self.state.mic_muted_until = time.monotonic() + config.ECHO_TAIL_SECONDS
                self.state.level = 0.0
                if self.state.mode == "speaking":
                    self.state.set_mode("idle")
                self._cv.notify_all()

    def _synth_worker(self) -> None:
        while True:
            item = self._synth_q.get()
            text, lang = item
            try:
                pcm, sr = self.synth.synthesize(text, lang)
            except Exception as e:
                # Text was already printed; keep going without audio. Warn once, not per sentence.
                self.failures += 1
                if not self.voice_down:
                    self.voice_down = True
                    log.warning("voice unavailable (no internet?), showing replies as text: %s", e)
                else:
                    log.debug("voice still unavailable: %s", e)
                self._done_one()
                continue
            if self.voice_down:
                self.voice_down = False
                log.warning("voice is back")
            self._play_q.put((pcm, sr))

    def _play_worker(self) -> None:
        while True:
            pcm, sr = self._play_q.get()
            self._stop.clear()
            self.state.set_mode("speaking")

            def level(v: float) -> None:
                self.state.level = min(1.0, v * 6)

            try:
                self.out.play(pcm, sr, level, self._stop)
            except Exception as e:
                self.failures += 1
                log.warning("%s", e)
            finally:
                self._done_one()
