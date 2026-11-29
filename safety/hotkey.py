"""Global kill-switch hotkey (default Ctrl+Alt+Esc) using RegisterHotKey.

Works whichever window has focus. Windows only; elsewhere it does nothing.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
from typing import Callable, Optional

log = logging.getLogger("onyx.safety")

_MODS = {"ctrl": 0x2, "control": 0x2, "alt": 0x1, "shift": 0x4, "win": 0x8}
_KEYS = {"esc": 0x1B, "escape": 0x1B, "space": 0x20, "pause": 0x13, "break": 0x13, "end": 0x23,
         "home": 0x24, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "backspace": 0x08}
_KEYS.update({f"f{i}": 0x6F + i for i in range(1, 13)})
MOD_NOREPEAT = 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012


def parse(combo: str) -> tuple[int, int]:
    """'ctrl+alt+esc' -> (modifiers, virtual key). Raises ValueError if unknown."""
    mods, vk = 0, None
    for part in combo.lower().replace(" ", "").split("+"):
        if part in _MODS:
            mods |= _MODS[part]
        elif part in _KEYS:
            vk = _KEYS[part]
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        else:
            raise ValueError(f"unknown key '{part}' in hotkey '{combo}'")
    if vk is None or mods == 0:
        raise ValueError(f"hotkey '{combo}' needs at least one modifier and one key")
    return mods, vk


class Hotkey:
    def __init__(self, combo: str, callback: Callable[[], None]):
        self.combo = combo
        self.callback = callback
        self.thread_id: Optional[int] = None
        self.registered = threading.Event()
        self.failed: Optional[str] = None
        self._done = threading.Event()

    def start(self) -> bool:
        """Start listening; returns False if the hotkey couldn't be registered."""
        if sys.platform != "win32" or not self.combo:
            return False
        threading.Thread(target=self._run, name="kill-hotkey", daemon=True).start()
        self._done.wait(3)
        return self.registered.is_set()

    def _run(self) -> None:
        from ctypes import wintypes as wt
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32")
        user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
        try:
            mods, vk = parse(self.combo)
        except ValueError as e:
            self.failed = str(e)
            self._done.set()
            return
        self.thread_id = kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, 1, mods | MOD_NOREPEAT, vk):
            self.failed = f"{self.combo} is already used by another program (error {ctypes.get_last_error()})"
            self._done.set()
            return
        self.registered.set()
        self._done.set()
        msg = wt.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    try:
                        self.callback()
                    except Exception:
                        log.exception("hotkey callback failed")
        finally:
            user32.UnregisterHotKey(None, 1)

    def stop(self) -> None:
        if self.thread_id and sys.platform == "win32":
            ctypes.WinDLL("user32").PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
