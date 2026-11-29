"""Start Onyx when you sign in to Windows (per user; no admin rights).

Writes HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run\\Onyx.
"""
from __future__ import annotations

import sys
from pathlib import Path

import config

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Onyx"


def command() -> str:
    """pythonw (no console window) running main.py from this folder."""
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    if pythonw.exists():
        exe = pythonw
    return f'"{exe}" "{config.BASE_DIR / "main.py"}" --background'


def is_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, NAME)
            return True
    except OSError:
        return False


def enable() -> None:
    if sys.platform != "win32":
        raise OSError("starting with Windows only works on Windows")
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, command())


def disable() -> None:
    if sys.platform != "win32":
        return
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, NAME)
    except FileNotFoundError:
        pass
