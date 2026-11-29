"""Onyx's own settings by voice: reply language, voice, speed, start with Windows."""
from __future__ import annotations

from typing import Callable, Optional

import settings
from tools.registry import ToolResult, tool

ui_hook: Optional[Callable[[], None]] = None  # set by main.py: opens the settings window

_LANG_NAMES = {"english": "en", "angrezi": "en", "अंग्रेज़ी": "en", "अंग्रेजी": "en", "इंग्लिश": "en", "इंग्रजी": "en",
               "hindi": "hi", "हिंदी": "hi", "हिन्दी": "hi", "marathi": "mr", "मराठी": "mr",
               "auto": "auto", "same": "auto", "mine": "auto", "my language": "auto"}


def lang_code(name: str) -> Optional[str]:
    n = str(name).strip().lower()
    if n in ("en", "hi", "mr", "auto"):
        return n
    for k, v in _LANG_NAMES.items():
        if k in n:
            return v
    return None


@tool
def set_reply_language(language: str) -> ToolResult:
    """Make Onyx always reply in one language ("english", "hindi", "marathi"), or "auto" to match the user."""
    code = lang_code(language)
    if code is None:
        return ToolResult(False, f"'{language}' isn't a language I speak")
    settings.set("reply_language", code)
    return ToolResult(True, f"reply language: {code}", code)


@tool
def set_voice(voice: str) -> ToolResult:
    """Change Onyx's voice: "female" or "male"."""
    v = str(voice).strip().lower()
    v = "male" if v in ("male", "man", "boy", "पुरुष", "आदमी") else "female" if v in (
        "female", "woman", "girl", "महिला", "औरत", "स्त्री") else v
    if v not in ("male", "female"):
        return ToolResult(False, "the voice can be female or male")
    settings.set("voice", v)
    return ToolResult(True, f"voice: {v}", v)


@tool
def set_speech_rate(change: str) -> ToolResult:
    """Speak "faster", "slower", "normal", or a percent like "+10"."""
    c = str(change).strip().lower()
    now = settings.get("speech_rate")
    new = now + 10 if c in ("faster", "quicker", "fast") else now - 10 if c in ("slower", "slow") else \
        5 if c in ("normal", "default") else None
    if new is None:
        try:
            new = int(c.rstrip("%"))
        except ValueError:
            return ToolResult(False, f"'{change}' isn't a speed")
    new = settings.set("speech_rate", new)
    return ToolResult(True, f"speech rate {new:+d}%", new)


@tool(confirm="start Onyx automatically when you sign in to Windows")
def start_with_windows(enabled: bool = True) -> ToolResult:
    """Start Onyx automatically when the user signs in to Windows (or stop doing so)."""
    from desktop import autostart
    on = str(enabled).lower() not in ("false", "0", "no", "off")
    autostart.enable() if on else autostart.disable()
    return ToolResult(True, "starts with Windows" if on else "won't start with Windows", on)


@tool
def open_settings() -> ToolResult:
    """Open Onyx's settings window."""
    if ui_hook is None:
        return ToolResult(False, "the settings window needs the circle on screen (start without --no-orb)")
    ui_hook()
    return ToolResult(True, "opened the settings window")
