"""Voices that work without internet.

PiperSynth: Piper neural voices (download once, see README):
    python -m piper.download_voices --download-dir models/piper en_US-lessac-medium hi_IN-rohan-medium
SapiSynth: the voices built into Windows (English always; Hindi/Marathi if the
Windows language pack with speech is installed).
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path

import numpy as np

import config
from voice.tts import TTSError

log = logging.getLogger("onyx.tts")


class PiperSynth:
    def __init__(self):
        self._voices: dict[str, object] = {}
        self._lock = threading.Lock()

    def _voice(self, lang: str):
        name = config.PIPER_VOICES.get(lang) or config.PIPER_VOICES.get("en")
        path = Path(config.PIPER_DIR) / f"{name}.onnx"
        if not path.exists():
            raise TTSError(f"Piper voice {name} isn't downloaded")
        with self._lock:
            if str(path) not in self._voices:
                try:
                    from piper import PiperVoice
                except ImportError as e:
                    raise TTSError("piper-tts isn't installed") from e
                self._voices[str(path)] = PiperVoice.load(str(path))
            return self._voices[str(path)]

    def synthesize(self, text: str, lang: str) -> tuple[np.ndarray, int]:
        voice = self._voice(lang)
        chunks = list(voice.synthesize(text))
        if not chunks:
            raise TTSError("Piper produced no audio")
        pcm = np.concatenate([np.asarray(c.audio_int16_array, dtype=np.int16).reshape(-1) for c in chunks])
        return pcm, int(chunks[0].sample_rate)


# Windows language IDs of the SAPI voices that can read each language.
_LCIDS = {"en": {"409", "809", "4009", "c09", "1009"}, "hi": {"439"}, "mr": {"44e", "439"}}


class SapiSynth:
    """Windows' built-in voices through SAPI (no internet, no download)."""

    SAFT22kHz16BitMono = 22

    def synthesize(self, text: str, lang: str) -> tuple[np.ndarray, int]:
        import sys
        if sys.platform != "win32":
            raise TTSError("Windows voices only exist on Windows")
        try:
            import comtypes
            import comtypes.client as cc
        except ImportError as e:
            raise TTSError("comtypes isn't installed") from e
        try:
            comtypes.CoInitialize()
        except OSError:
            pass
        voice = cc.CreateObject("SAPI.SpVoice")
        wanted = _LCIDS.get(lang, _LCIDS["en"])
        chosen = None
        tokens = voice.GetVoices()
        for i in range(tokens.Count):
            tok = tokens.Item(i)
            langs = {x.strip().lower() for x in str(tok.GetAttribute("Language") or "").split(";")}
            if langs & wanted:
                chosen = tok
                break
        if chosen is None:
            raise TTSError(f"no Windows voice for {lang}")
        voice.Voice = chosen
        fmt = cc.CreateObject("SAPI.SpAudioFormat")
        fmt.Type = self.SAFT22kHz16BitMono
        stream = cc.CreateObject("SAPI.SpMemoryStream")
        stream.Format = fmt
        voice.AudioOutputStream = stream
        voice.Speak(text, 0)
        data = bytes(stream.GetData())
        if not data:
            raise TTSError("the Windows voice produced no audio")
        return np.frombuffer(data, dtype=np.int16), 22050
