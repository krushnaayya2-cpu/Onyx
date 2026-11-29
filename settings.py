"""Your settings, saved in data/settings.json (they override config.py).

Changed from the settings window, the tray, or by voice ("change your voice to
Hindi", "use a male voice", "speak slower"). Only the keys below can be set.
"""
from __future__ import annotations

import json
import logging
import threading
from typing import Any

import config

log = logging.getLogger("onyx.settings")

# key -> (default, allowed values or None for free value, type)
SCHEMA: dict[str, tuple[Any, Any, type]] = {
    "reply_language": ("auto", ("auto", "en", "hi", "mr"), str),  # auto = the language you used
    "voice": ("female", ("female", "male"), str),
    "speech_rate": (5, None, int),  # percent faster (+) or slower (-) than normal, -50..50
    "barge_in": (True, None, bool),
    "chime": (True, None, bool),
    "ai_monthly_budget_usd": (5.0, None, float),
    "wake_strictness": (0.8, None, float),  # 0.6 (easy) .. 0.95 (strict)
}

VOICES = {
    "female": {"en": "en-IN-NeerjaNeural", "hi": "hi-IN-SwaraNeural", "mr": "mr-IN-AarohiNeural"},
    "male": {"en": "en-IN-PrabhatNeural", "hi": "hi-IN-MadhurNeural", "mr": "mr-IN-ManoharNeural"},
}

_lock = threading.Lock()
_values: dict[str, Any] = {}
listeners: list = []  # called with (key, value) after a change (e.g. the tray icon)


def _path():
    return config.DATA_DIR / "settings.json"


def _clean(key: str, value: Any) -> Any:
    if key not in SCHEMA:
        raise KeyError(f"unknown setting '{key}'")
    default, allowed, typ = SCHEMA[key]
    if typ is bool and isinstance(value, str):
        value = value.strip().lower() in ("1", "true", "yes", "on")
    value = typ(value)
    if allowed is not None and value not in allowed:
        raise ValueError(f"{key} must be one of {', '.join(map(str, allowed))}")
    if key == "speech_rate":
        value = max(-50, min(50, value))
    if key == "wake_strictness":
        value = max(0.6, min(0.95, value))
    if key == "ai_monthly_budget_usd":
        value = max(0.0, value)
    return value


def load() -> dict[str, Any]:
    with _lock:
        _values.clear()
        _values.update({k: v[0] for k, v in SCHEMA.items()})
        try:
            saved = json.loads(_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        for k, v in saved.items():
            try:
                _values[k] = _clean(k, v)
            except (KeyError, ValueError, TypeError):
                log.warning("ignoring bad setting %s=%r", k, v)
    apply()
    return dict(_values)


def get(key: str) -> Any:
    if not _values:
        load()
    return _values.get(key, SCHEMA[key][0])


def set(key: str, value: Any) -> Any:
    value = _clean(key, value)
    with _lock:
        if not _values:
            _values.update({k: v[0] for k, v in SCHEMA.items()})
        _values[key] = value
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _path().with_suffix(".tmp")
        tmp.write_text(json.dumps(_values, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_path())
    apply()
    for fn in list(listeners):
        try:
            fn(key, value)
        except Exception:
            log.exception("settings listener failed")
    log.info("setting %s = %r", key, value)
    return value


def apply() -> None:
    """Push the settings into the running config."""
    v = _values
    config.VOICES = dict(VOICES[v.get("voice", "female")])
    rate = int(v.get("speech_rate", 5))
    config.TTS_RATE = f"{rate:+d}%"
    config.BARGE_IN = bool(v.get("barge_in", True))
    config.CHIME = bool(v.get("chime", True))
    config.AI_MONTHLY_BUDGET_USD = float(v.get("ai_monthly_budget_usd", 5.0))
    config.WAKE_FUZZY = float(v.get("wake_strictness", 0.8))
    lang = v.get("reply_language", "auto")
    if lang != "auto":
        config.DEFAULT_LANG = lang


def reply_language() -> str | None:
    """A fixed reply language, or None to answer in the language you used."""
    lang = get("reply_language")
    return None if lang == "auto" else lang
