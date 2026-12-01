"""Wake word detection.

Two engines:
- openWakeWord (if a trained models/onyx.onnx exists): listens to raw audio,
  so nothing is transcribed until "Onyx" is heard. Lowest CPU, most reliable.
- Text match (default / fallback): each utterance is transcribed and the wake
  word must be the FIRST word (after an optional "hey/ok/arre"). Saying
  "my onyx ring" or "only" does not trigger it.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import numpy as np

import config
from voice.text import normalize, similar, tokens

log = logging.getLogger("onyx.wake")

_VARIANTS = sorted({normalize(w).replace(" ", "") for w in config.WAKE_WORDS})
_PREFIXES = {normalize(p) for p in config.WAKE_PREFIXES}


def add_wake_word(word: str) -> None:
    """Accept another spelling of "Onyx" from now on (e.g. how Whisper hears your accent)."""
    global _VARIANTS
    v = normalize(word).replace(" ", "")
    if v and v not in _VARIANTS:
        config.WAKE_WORDS.append(word.lower())
        _VARIANTS = sorted(set(_VARIANTS) | {v})


@dataclass
class WakeMatch:
    matched: bool
    command: str = ""  # what was said after the wake word (original script)


def _is_wake(word: str, threshold: float | None = None) -> bool:
    threshold = config.WAKE_FUZZY if threshold is None else threshold
    w = normalize(word).replace(" ", "")
    if len(w) < 4:
        return w in _VARIANTS  # "one", "on", "oh" must never fuzzy-match
    # Must start with the same sound ("phonics" is not "onics"), then be close.
    return any(w == v or (w[0] == v[0] and similar(w, v) >= threshold) for v in _VARIANTS)


def _gate_word(word: str) -> bool:
    w = normalize(word).replace(" ", "")
    # The tiny model often gets the first vowel wrong ("Annex", "Enix"): forgive that, nothing else.
    return _is_wake(w) or (len(w) >= 4 and w[0] in "ae" and _is_wake("o" + w[1:]))


def might_be_wake(text: str) -> bool:
    """A forgiving check for the small gate model's text (the full model checks again strictly):
    the wake word anywhere in the first four words, first-vowel slips allowed."""
    words = tokens(text)[:4]
    for i, w in enumerate(words):
        if _gate_word(w) or (i + 1 < len(words) and len(normalize(w)) <= 2 and _gate_word(w + words[i + 1])):
            return True
    return False


def match_wake(text: str) -> WakeMatch:
    """Is this utterance addressed to Onyx? If so, return the command part.

    The wake word must be the first word, optionally after up to two greetings
    ("hey", "ok", "अरे"). Whisper sometimes splits it ("On X", "O nix"), so a
    short first piece joined with the next word also counts.
    """
    words = tokens(text)
    for k in range(min(3, len(words))):
        if k > 0 and normalize(words[k - 1]) not in _PREFIXES:
            break  # something other than a greeting came first
        if _is_wake(words[k]):
            return WakeMatch(True, " ".join(words[k + 1:]).strip())
        if (k + 1 < len(words) and len(normalize(words[k])) <= 2
                and _is_wake(words[k] + words[k + 1], max(config.WAKE_FUZZY, 0.85))):  # noqa: E501
            return WakeMatch(True, " ".join(words[k + 2:]).strip())
    return WakeMatch(False)


class OpenWakeWord:
    """Wrapper around openWakeWord. Feed 16 kHz float32 frames of any size."""

    CHUNK = 1280  # 80 ms, what openWakeWord expects

    def __init__(self, model_path=config.OWW_MODEL, threshold=config.OWW_THRESHOLD):
        from openwakeword.model import Model  # optional dependency

        self.model = Model(wakeword_models=[str(model_path)], inference_framework="onnx")
        self.threshold = threshold
        self._buf = np.zeros(0, dtype=np.int16)

    def feed(self, frame: np.ndarray) -> bool:
        pcm = (np.clip(frame, -1, 1) * 32767).astype(np.int16)
        self._buf = np.concatenate([self._buf, pcm])
        hit = False
        while len(self._buf) >= self.CHUNK:
            chunk, self._buf = self._buf[: self.CHUNK], self._buf[self.CHUNK:]
            scores = self.model.predict(chunk)
            if max(scores.values(), default=0.0) >= self.threshold:
                hit = True
        if hit:
            self.model.reset()
        return hit


def make_detector() -> Optional[OpenWakeWord]:
    """openWakeWord if configured and available, else None (= text match)."""
    engine = config.WAKE_ENGINE
    if engine == "text":
        return None
    if not config.OWW_MODEL.exists():
        if engine == "openwakeword":
            log.warning("WAKE_ENGINE=openwakeword but %s is missing; using text match", config.OWW_MODEL)
        return None
    try:
        det = OpenWakeWord()
        log.info("wake word: openWakeWord (%s)", config.OWW_MODEL.name)
        return det
    except Exception as e:
        log.warning("openWakeWord unavailable (%s); using text match", e)
        return None
