"""Energy-based speech detection with an auto-calibrated noise threshold.

Pure numpy, no audio device needed, so it is fully unit-testable.
Whisper's own VAD filter runs later as a second check on each utterance.
"""
from __future__ import annotations

from collections import deque
from typing import Iterable, Optional

import numpy as np

import config


def rms(frame: np.ndarray) -> float:
    if frame.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(frame, dtype=np.float64))))


def calibrate_threshold(frames: Iterable[np.ndarray]) -> tuple[float, float]:
    """Return (noise_floor, threshold) from a sample of room noise.

    Uses the median frame level: steady fan/AC noise is in every frame so it
    counts fully, while clicks or someone talking during start-up (less than
    half the frames) don't push the threshold up. Segmenter keeps adapting.
    """
    levels = [rms(f) for f in frames]
    if not levels:
        return config.MIN_THRESHOLD / config.NOISE_MULTIPLIER, config.MIN_THRESHOLD
    floor = float(np.median(levels))
    return floor, _clamp(floor * config.NOISE_MULTIPLIER)


def _clamp(threshold: float) -> float:
    return min(max(threshold, config.MIN_THRESHOLD), config.MAX_THRESHOLD)


class Segmenter:
    """Feed fixed-size float32 frames; get back whole utterances.

    An utterance starts when a frame is louder than the threshold and ends
    after SILENCE_SECONDS of quiet. While idle the noise floor slowly follows
    the room, so the threshold adapts if a fan turns on.
    """

    def __init__(self, noise_floor: float, frame_ms: int = config.FRAME_MS,
                 silence_s: float | None = None, max_s: float | None = None):
        self.frame_s = frame_ms / 1000.0
        self.silence_s = config.SILENCE_SECONDS if silence_s is None else silence_s
        self.max_s = config.MAX_UTTERANCE_SECONDS if max_s is None else max_s
        self.noise_floor = noise_floor
        self.threshold = _clamp(noise_floor * config.NOISE_MULTIPLIER)
        self._pre = deque(maxlen=max(1, int(config.PRE_ROLL_SECONDS / self.frame_s)))
        self._buf: list[np.ndarray] = []
        self._speech_frames = 0
        self._silent_frames = 0
        self.in_speech = False
        self.last_level = 0.0

    def reset(self) -> None:
        self._pre.clear()
        self._buf = []
        self._speech_frames = self._silent_frames = 0
        self.in_speech = False

    def feed(self, frame: np.ndarray) -> Optional[np.ndarray]:
        level = rms(frame)
        self.last_level = level
        loud = level > self.threshold

        if not self.in_speech:
            if loud:
                self.in_speech = True
                self._buf = list(self._pre)
                self._buf.append(frame)
                self._speech_frames, self._silent_frames = 1, 0
            else:
                self._pre.append(frame)
                # Follow the room's noise, but only while nobody is talking.
                a = config.NOISE_ADAPT
                self.noise_floor = (1 - a) * self.noise_floor + a * level
                self.threshold = _clamp(self.noise_floor * config.NOISE_MULTIPLIER)
            return None

        self._buf.append(frame)
        if loud:
            self._speech_frames += 1
            self._silent_frames = 0
        else:
            self._silent_frames += 1

        duration = len(self._buf) * self.frame_s
        ended = self._silent_frames * self.frame_s >= self.silence_s
        if ended or duration >= self.max_s:
            speech_s = self._speech_frames * self.frame_s
            audio = np.concatenate(self._buf)
            self.reset()
            if speech_s >= config.MIN_SPEECH_SECONDS:
                return audio
        return None

    def level01(self) -> float:
        """Loudness mapped to 0..1 for the orb."""
        if self.threshold <= 0:
            return 0.0
        return float(min(1.0, max(0.0, (self.last_level / self.threshold - 0.5) / 4)))
