"""Speech to text with faster-whisper. The model is loaded once and kept."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

import numpy as np

import config

log = logging.getLogger("onyx.stt")
gpu_note = ""  # why the GPU isn't used, if it isn't (shown by --check and --doctor)


@dataclass
class Transcript:
    text: str
    lang: str
    lang_prob: float
    seconds: float


def pick_device(probe: bool = True) -> tuple[str, str]:
    """GPU if one is usable, otherwise CPU int8.

    "Usable" is tested once in a separate process (voice/gpu.py): a missing CUDA DLL can
    crash the program outright, and then the CPU is the safe choice."""
    global gpu_note
    from voice.gpu import add_cuda_dll_dirs
    add_cuda_dll_dirs()
    device, compute = config.WHISPER_DEVICE, config.WHISPER_COMPUTE
    auto = device == "auto"
    if auto:
        try:
            import ctranslate2
            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            device = "cpu"
    if compute == "auto" or (device == "cpu" and "float16" in compute):
        compute = "float16" if device == "cuda" else "int8"
    if auto and device == "cuda" and probe:
        from voice.gpu import gpu_works
        ok, why = gpu_works(model_name("cuda"), compute)
        if not ok:
            gpu_note = why
            log.warning("Whisper can't use the GPU (%s); using the CPU", why)
            device, compute = "cpu", "int8"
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
    """WHISPER_MODEL, or for "auto": large-v3-turbo on a GPU (much better Hindi/Marathi), small on CPU.

    (perf.hardware fills in "auto" from the actual GPU memory at start-up.)"""
    if config.WHISPER_MODEL != "auto":
        return config.WHISPER_MODEL
    return "large-v3-turbo" if device == "cuda" else "small"


def _applied(key: str) -> bool:
    try:
        from perf import hardware
        return key in hardware.applied
    except Exception:
        return False


def cpu_model_name() -> str:
    """The model to use on the CPU: "small" unless you chose one yourself (turbo is too slow on a CPU)."""
    return "small" if config.WHISPER_MODEL == "auto" or _applied("WHISPER_MODEL") else config.WHISPER_MODEL


def cpu_gate_name() -> str:
    """On the CPU the tiny wake check pays off, even if the GPU plan had switched it off."""
    return "tiny" if _applied("WAKE_GATE_MODEL") else gate_model_name("cpu")


def _gpu_trouble(e: Exception) -> bool:
    msg = str(e).lower()
    return any(w in msg for w in ("out of memory", "cuda", "cublas", "cudnn"))


def _threads() -> int:
    return config.WHISPER_THREADS if isinstance(config.WHISPER_THREADS, int) else 0


def gate_model_name(device: str) -> str:
    g = config.WAKE_GATE_MODEL
    if g == "auto":
        return "" if device == "cuda" else "tiny"
    return g or ""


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
        self.gate = None  # small "is it Onyx?" model (CPU only)
        self.gate_calls = 0
        self.full_calls = 0

    def load(self) -> None:
        from voice.gpu import add_cuda_dll_dirs
        add_cuda_dll_dirs()  # before CTranslate2 looks for cuBLAS/cuDNN
        from faster_whisper import WhisperModel

        device, compute = pick_device()
        t = time.monotonic()
        self.hint = build_hint()
        try:
            name = cpu_model_name() if device == "cpu" else model_name(device)
            self.model = WhisperModel(name, device=device, compute_type=compute, cpu_threads=_threads())
            self.device = device
            # Warm-up pass so the first real command isn't slow (and a GPU short of memory shows up now).
            self._run(np.zeros(config.SAMPLE_RATE // 2, dtype=np.float32), "en")
        except Exception as e:
            if device == "cpu":
                raise
            # A GPU without the right CUDA/cuDNN DLLs is common on Windows, and a 4 GB one can be full.
            log.warning("Whisper on the GPU failed (%s); using the CPU", e)
            self._use_cpu()
            device, compute = "cpu", "int8"
        self._load_gate()
        log.info("whisper %s on %s/%s loaded in %.1fs", self.model_name, device, compute, time.monotonic() - t)

    @property
    def model_name(self) -> str:
        return cpu_model_name() if self.device == "cpu" else model_name(self.device)

    def _use_cpu(self) -> None:
        from faster_whisper import WhisperModel
        self.model = None
        self.device = "cpu"
        self.model = WhisperModel(cpu_model_name(), device="cpu", compute_type="int8", cpu_threads=_threads())
        self._run(np.zeros(config.SAMPLE_RATE // 2, dtype=np.float32), "en")

    def _load_gate(self) -> None:
        from faster_whisper import WhisperModel
        gate = cpu_gate_name() if self.device == "cpu" else gate_model_name(self.device)
        if self.gate is None and gate and gate != self.model_name:
            try:
                self.gate = WhisperModel(gate, device="cpu", compute_type="int8", cpu_threads=_threads())
                log.info("wake check: whisper %s first, the full model only after 'Onyx'", gate)
            except Exception as e:
                log.warning("wake check model unavailable (%s); every utterance uses the full model", e)

    def _run(self, audio: np.ndarray, language: str | None):
        try:
            return self._run_once(audio, language)
        except Exception as e:
            if self.device != "cuda" or not _gpu_trouble(e):
                raise
            # The GPU ran out of memory (e.g. the screen-reading model was loaded beside the brain):
            # keep listening on the CPU instead of failing every command.
            log.warning("Whisper GPU error (%s); switching to the CPU", e)
            self._use_cpu()
            self._load_gate()
            return self._run_once(audio, language)

    def _run_once(self, audio: np.ndarray, language: str | None):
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
            self.full_calls += 1
            return self._transcribe(audio, language)

    def quick_text(self, audio: np.ndarray) -> str | None:
        """What the small wake-check model hears in the first seconds, or None if there's no gate.

        Background talk (TV, people) is dropped here, so the big model only runs for "Onyx ...".
        """
        if self.gate is None:
            return None
        clip = audio[: config.SAMPLE_RATE * 3]  # the wake word comes first
        with self._lock:
            self.gate_calls += 1
            segments, _info = self.gate.transcribe(clip, beam_size=1, vad_filter=True,
                                                   condition_on_previous_text=False, without_timestamps=True,
                                                   initial_prompt="Onyx, ओनिक्स.")
            return " ".join(s.text.strip() for s in segments).strip()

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
