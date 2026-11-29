"""Microphone stream. Frames go into a queue from the audio callback.

Echo protection: while Onyx is speaking (and for ECHO_TAIL_SECONDS after)
incoming frames are dropped, so Onyx never transcribes its own voice.
"""
from __future__ import annotations

import logging
import queue
import time
from typing import Optional

import numpy as np

import config
from state import State

log = logging.getLogger("onyx.mic")


class MicError(RuntimeError):
    pass


class Microphone:
    def __init__(self, state: State):
        self.state = state
        self.frame_len = int(config.SAMPLE_RATE * config.FRAME_MS / 1000)
        self.q: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=1000)
        # While Onyx speaks, audio goes here instead, only to listen for "Onyx stop".
        self.barge_q: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=300)
        self._stream = None
        self.errors = 0

    def start(self) -> None:
        try:
            import sounddevice as sd  # imported here so a missing PortAudio is a MicError
        except OSError as e:
            raise MicError(f"audio library not available: {e}") from e
        try:
            self._stream = sd.InputStream(
                samplerate=config.SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=self.frame_len,
                device=config.MIC_DEVICE,
                callback=self._callback,
            )
            self._stream.start()
        except Exception as e:  # PortAudioError, ValueError for a bad device...
            raise MicError(f"cannot open microphone: {e}") from e
        log.info("microphone open (%s)", self._stream.device)

    def _callback(self, indata, frames, time_info, status) -> None:
        if status:
            self.errors += 1
        if not self.state.mic_open():
            # Onyx is talking: keep the audio away from normal listening (no echo loops);
            # it's only checked for an interruption ("Onyx stop").
            if config.BARGE_IN:
                try:
                    self.barge_q.put_nowait(indata[:, 0].copy())
                except queue.Full:
                    pass
            return
        try:
            self.q.put_nowait(indata[:, 0].copy())
        except queue.Full:
            pass  # assistant is busy; dropping old audio is fine

    def read(self, timeout: float = 0.5) -> Optional[np.ndarray]:
        try:
            return self.q.get(timeout=timeout)
        except queue.Empty:
            return None

    def flush(self) -> None:
        """Throw away anything buffered (e.g. audio recorded while thinking)."""
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                return

    def record(self, seconds: float) -> list[np.ndarray]:
        frames, end = [], time.monotonic() + seconds
        while time.monotonic() < end:
            f = self.read(timeout=0.2)
            if f is not None:
                frames.append(f)
        return frames

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
