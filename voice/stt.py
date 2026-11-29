"""Speech to text with faster-whisper. The model is loaded once and kept."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import numpy as np

import config

log = logging.getLogger("onyx.stt")


@dataclass
class Transcript:
    text: str
    lang: str
    lang_prob: float
    seconds: float


def pick_device() -> tuple[str, str]:
    """GPU if one is usable, otherwise CPU int8."""
    device, compute = config.WHISPER_DEVICE, config.WHISPER_COMPUTE
    if device == "auto":
        try:
            import ctranslate2
            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            device = "cpu"
    if compute == "auto":
        compute = "float16" if device == "cuda" else "int8"
    return device, compute


def choose_language(detected: str, probs: list[tuple[str, float]] | None) -> str | None:
    """Keep the detected language if supported; otherwise the likeliest supported one.

    Whisper often hears Hindi as Urdu (Arabic script) and Marathi as Hindi;
    restricting to LANGUAGES fixes the first and helps the second.
    """
    if detected in config.LANGUAGES:
        return None  # no need to re-run
    for code, _p in sorted(probs or [], key=lambda x: -x[1]):
        if code in config.LANGUAGES:
            return code
    return "hi" if detected == "ur" else config.DEFAULT_LANG


class Transcriber:
    def __init__(self):
        self.model = None
        self.device = "cpu"

    def load(self) -> None:
        from faster_whisper import WhisperModel

        device, compute = pick_device()
        t = time.monotonic()
        try:
            self.model = WhisperModel(config.WHISPER_MODEL, device=device, compute_type=compute)
        except Exception as e:
            if device == "cpu":
                raise
            # A GPU without the right CUDA/cuDNN DLLs is common on Windows.
            log.warning("GPU load failed (%s); using CPU", e)
            device, compute = "cpu", "int8"
            self.model = WhisperModel(config.WHISPER_MODEL, device=device, compute_type=compute)
        self.device = device
        # Warm-up pass so the first real command isn't slow.
        self._run(np.zeros(config.SAMPLE_RATE // 2, dtype=np.float32), "en")
        log.info("whisper %s on %s/%s loaded in %.1fs", config.WHISPER_MODEL, device, compute, time.monotonic() - t)

    def _run(self, audio: np.ndarray, language: str | None):
        segments, info = self.model.transcribe(
            audio,
            language=language,
            beam_size=config.WHISPER_BEAM,
            vad_filter=True,  # Silero VAD drops clicks/noise our energy VAD let through
            condition_on_previous_text=False,
            without_timestamps=True,
            initial_prompt=config.WHISPER_HINT,
        )
        text = " ".join(s.text.strip() for s in segments).strip()
        return text, info

    def transcribe(self, audio: np.ndarray, language: str | None = None) -> Transcript:
        if self.model is None:
            raise RuntimeError("Transcriber.load() was not called")
        t = time.monotonic()
        text, info = self._run(audio, language)
        lang = language or info.language
        if language is None:
            retry = choose_language(info.language, getattr(info, "all_language_probs", None))
            if retry:
                text, info = self._run(audio, retry)
                lang = retry
        # Whisper echoes the prompt on silence; that's not a command.
        if text and text.strip() in config.WHISPER_HINT:
            text = ""
        return Transcript(text, lang, float(info.language_probability or 0), time.monotonic() - t)
