"""Speech to text with faster-whisper. The model is loaded once and kept."""
from __future__ import annotations

import logging
import threading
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


def model_name(device: str) -> str:
    """WHISPER_MODEL, or for "auto": large-v3-turbo on a GPU (much better Hindi/Marathi), small on CPU."""
    if config.WHISPER_MODEL != "auto":
        return config.WHISPER_MODEL
    return "large-v3-turbo" if device == "cuda" else "small"


def build_hint() -> str:
    """Words Whisper should expect: the wake word, your apps, and your own extra words."""
    words = [config.WHISPER_HINT]
    words += [n for n in config.APPS if n.isascii()]
    try:
        from tools.apps import start_menu_apps
        words += [a.key for a in start_menu_apps()[:25]]
    except Exception:
        pass
    words += list(config.WHISPER_EXTRA_WORDS)
    seen, out = set(), []
    for w in ", ".join(words).split(", "):
        if w and w.lower() not in seen:
            seen.add(w.lower())
            out.append(w)
    return ", ".join(out)[:600]  # Whisper reads at most ~224 tokens of prompt


class Transcriber:
    def __init__(self):
        self.model = None
        self.device = "cpu"
        self.hint = config.WHISPER_HINT
        self._lock = threading.Lock()  # the voice loop and the barge-in listener share one model

    def load(self) -> None:
        from faster_whisper import WhisperModel

        device, compute = pick_device()
        t = time.monotonic()
        self.hint = build_hint()
        try:
            self.model = WhisperModel(model_name(device), device=device, compute_type=compute)
        except Exception as e:
            if device == "cpu":
                raise
            # A GPU without the right CUDA/cuDNN DLLs is common on Windows.
            log.warning("GPU load failed (%s); using CPU", e)
            device, compute = "cpu", "int8"
            self.model = WhisperModel(model_name("cpu"), device=device, compute_type=compute)
        self.device = device
        # Warm-up pass so the first real command isn't slow.
        self._run(np.zeros(config.SAMPLE_RATE // 2, dtype=np.float32), "en")
        log.info("whisper %s on %s/%s loaded in %.1fs", model_name(device), device, compute, time.monotonic() - t)

    def _run(self, audio: np.ndarray, language: str | None):
        segments, info = self.model.transcribe(
            audio,
            language=language,
            beam_size=config.WHISPER_BEAM,
            vad_filter=True,  # Silero VAD drops clicks/noise our energy VAD let through
            condition_on_previous_text=False,
            without_timestamps=True,
            initial_prompt=self.hint,
        )
        text = " ".join(s.text.strip() for s in segments).strip()
        return text, info

    def transcribe(self, audio: np.ndarray, language: str | None = None) -> Transcript:
        if self.model is None:
            raise RuntimeError("Transcriber.load() was not called")
        with self._lock:
            return self._transcribe(audio, language)

    def _transcribe(self, audio: np.ndarray, language: str | None) -> Transcript:
        t = time.monotonic()
        text, info = self._run(audio, language)
        lang = language or info.language
        if language is None:
            retry = choose_language(info.language, getattr(info, "all_language_probs", None))
            if retry:
                text, info = self._run(audio, retry)
                lang = retry
            if lang == "hi" and config.WHISPER_RECHECK_MARATHI and text:
                # Marathi heard as Hindi: if the words say Marathi, transcribe again as Marathi.
                from voice.language import detect_sentence
                if detect_sentence(text, "hi")[0] == "mr":
                    mr_text, mr_info = self._run(audio, "mr")
                    if mr_text:
                        text, info, lang = mr_text, mr_info, "mr"
        # Whisper echoes the prompt on silence; that's not a command.
        if text and (text.strip() in config.WHISPER_HINT or text.strip() in self.hint):
            text = ""
        return Transcript(text, lang, float(info.language_probability or 0), time.monotonic() - t)
