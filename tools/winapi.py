"""Thin ctypes layer over the Win32 calls Onyx needs (no pywin32 needed).

Every function raises NotOnWindows elsewhere, so tools can report it cleanly.
All handle types are declared explicitly: without that, 64-bit handles get
truncated to 32-bit ints, which is the classic ctypes bug on 64-bit Windows.
"""
from __future__ import annotations

import ctypes
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

IS_WINDOWS = sys.platform == "win32"


class NotOnWindows(RuntimeError):
    def __init__(self):
        super().__init__("this only works on Windows")


if IS_WINDOWS:
    from ctypes import wintypes as wt

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32")
    ole32 = ctypes.WinDLL("ole32")
    dwmapi = ctypes.WinDLL("dwmapi")
    powrprof = ctypes.WinDLL("powrprof")

    WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]

    def _sig(fn, res, *args):
        fn.restype, fn.argtypes = res, list(args)

    _sig(user32.EnumWindows, wt.BOOL, WNDENUMPROC, wt.LPARAM)
    _sig(user32.IsWindowVisible, wt.BOOL, wt.HWND)
    _sig(user32.IsIconic, wt.BOOL, wt.HWND)
    _sig(user32.IsZoomed, wt.BOOL, wt.HWND)
    _sig(user32.IsWindow, wt.BOOL, wt.HWND)
    _sig(user32.GetWindowTextLengthW, ctypes.c_int, wt.HWND)
    _sig(user32.GetWindowTextW, ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
    _sig(user32.GetWindowThreadProcessId, wt.DWORD, wt.HWND, ctypes.POINTER(wt.DWORD))
    _sig(user32.GetWindow, wt.HWND, wt.HWND, wt.UINT)
    _sig(user32.GetWindowLongPtrW, ctypes.c_ssize_t, wt.HWND, ctypes.c_int)
    _sig(user32.GetForegroundWindow, wt.HWND)
    _sig(user32.SetForegroundWindow, wt.BOOL, wt.HWND)
    _sig(user32.BringWindowToTop, wt.BOOL, wt.HWND)
    _sig(user32.ShowWindow, wt.BOOL, wt.HWND, ctypes.c_int)
    _sig(user32.PostMessageW, wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    _sig(user32.GetWindowRect, wt.BOOL, wt.HWND, ctypes.POINTER(wt.RECT))
    _sig(user32.SetWindowPos, wt.BOOL, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT)
    _sig(user32.MonitorFromWindow, wt.HMONITOR, wt.HWND, wt.DWORD)
    _sig(user32.GetMonitorInfoW, wt.BOOL, wt.HMONITOR, ctypes.POINTER(MONITORINFO))
    _sig(user32.keybd_event, None, wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t)
    _sig(user32.mouse_event, None, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t)
    _sig(user32.SetCursorPos, wt.BOOL, ctypes.c_int, ctypes.c_int)
    _sig(user32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
    _sig(user32.LockWorkStation, wt.BOOL)
    _sig(dwmapi.DwmGetWindowAttribute, ctypes.c_long, wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD)
    _sig(powrprof.SetSuspendState, wt.BOOLEAN, wt.BOOLEAN, wt.BOOLEAN, wt.BOOLEAN)
    _sig(shell32.SHGetKnownFolderPath, ctypes.c_long, ctypes.POINTER(GUID), wt.DWORD, wt.HANDLE,
         ctypes.POINTER(ctypes.c_wchar_p))
    _sig(ole32.CoTaskMemFree, None, ctypes.c_void_p)


def _need() -> None:
    if not IS_WINDOWS:
        raise NotOnWindows()


SW_MAXIMIZE, SW_MINIMIZE, SW_RESTORE = 3, 6, 9
WM_CLOSE = 0x0010
GW_OWNER = 4
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
DWMWA_EXTENDED_FRAME_BOUNDS, DWMWA_CLOAKED = 9, 14
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP = 0x1, 0x2
VK = {
    "volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF,
    "next": 0xB0, "previous": 0xB1, "stop": 0xB2, "play_pause": 0xB3,
    "alt": 0x12, "win": 0x5B, "left": 0x25, "right": 0x27, "up": 0x26, "down": 0x28,
    "d": 0x44, "tab": 0x09,
}


@dataclass
class Window:
    hwnd: int
    title: str
    pid: int
    exe: str  # e.g. "notepad.exe" (lowercase)


def _title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _cloaked(hwnd) -> bool:
    """UWP/background windows that are 'visible' but not on screen."""
    val = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(val), ctypes.sizeof(val))
    return val.value != 0


def _exe(pid: int) -> str:
    try:
        import psutil
        return psutil.Process(pid).name().lower()
    except Exception:
        return ""


def list_windows() -> list[Window]:
    """Top-level windows a person would see in Alt+Tab, front to back."""
    _need()
    found: list[Window] = []

    @WNDENUMPROC
    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, GW_OWNER):
            return True
        if user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
            return True
        title = _title(hwnd)
        if not title or _cloaked(hwnd):
            return True
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        found.append(Window(int(hwnd), title, pid.value, _exe(pid.value)))
        return True

    user32.EnumWindows(cb, 0)
    return found


def foreground() -> Optional[int]:
    _need()
    h = user32.GetForegroundWindow()
    return int(h) if h else None


def exists(hwnd: int) -> bool:
    _need()
    return bool(user32.IsWindow(hwnd))


def is_minimized(hwnd: int) -> bool:
    _need()
    return bool(user32.IsIconic(hwnd))


def is_maximized(hwnd: int) -> bool:
    _need()
    return bool(user32.IsZoomed(hwnd))


def show(hwnd: int, cmd: int) -> None:
    _need()
    user32.ShowWindow(hwnd, cmd)


def focus(hwnd: int) -> bool:
    """Bring a window to the front. Windows blocks SetForegroundWindow from
    background processes unless a key was just pressed, hence the Alt tap."""
    _need()
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.keybd_event(VK["alt"], 0, 0, 0)
    user32.keybd_event(VK["alt"], 0, KEYEVENTF_KEYUP, 0)
    user32.BringWindowToTop(hwnd)
    ok = bool(user32.SetForegroundWindow(hwnd))
    time.sleep(0.05)
    return ok or foreground() == hwnd


def close(hwnd: int) -> None:
    """Polite close (like clicking X): apps still ask to save unsaved work."""
    _need()
    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def rect(hwnd: int) -> tuple[int, int, int, int]:
    _need()
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def work_area(hwnd: int) -> tuple[int, int, int, int]:
    """Usable area (without taskbar) of the monitor the window is on."""
    _need()
    mon = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(mon, ctypes.byref(info))
    w = info.rcWork
    return w.left, w.top, w.right, w.bottom


def move(hwnd: int, left: int, top: int, right: int, bottom: int) -> None:
    """Place the visible frame exactly (Windows 10/11 windows have invisible
    resize borders, so the outer rect is corrected by the frame bounds)."""
    _need()
    outer = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(outer))
    frame = wt.RECT()
    if dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(frame), ctypes.sizeof(frame)) != 0:
        frame = outer
    dl, dt = frame.left - outer.left, frame.top - outer.top
    dr, db = outer.right - frame.right, outer.bottom - frame.bottom
    user32.SetWindowPos(hwnd, None, left - dl, top - dt, (right - left) + dl + dr, (bottom - top) + dt + db,
                        0x0004 | 0x0010)  # SWP_NOZORDER | SWP_NOACTIVATE


def press(key: str, times: int = 1) -> None:
    """Tap a virtual key (media keys, volume keys, arrows...)."""
    _need()
    vk = VK[key]
    flags = KEYEVENTF_EXTENDEDKEY if vk >= 0xA6 else 0
    for _ in range(max(1, times)):
        user32.keybd_event(vk, 0, flags, 0)
        user32.keybd_event(vk, 0, flags | KEYEVENTF_KEYUP, 0)


def screen_size() -> tuple[int, int]:
    _need()
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def click(x: int, y: int) -> None:
    _need()
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    user32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP


def lock() -> None:
    _need()
    if not user32.LockWorkStation():
        raise OSError(ctypes.get_last_error(), "LockWorkStation failed")


def sleep() -> None:
    _need()
    powrprof.SetSuspendState(False, False, False)  # False = sleep, not hibernate


_FOLDERS = {
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
    "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "music": "4BD8D571-6D19-48D3-BE97-422220080E43",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
}


def known_folder(name: str) -> Optional[Path]:
    """Real location of Desktop/Documents/... (often moved into OneDrive)."""
    if not IS_WINDOWS or name not in _FOLDERS:
        return None
    u = uuid.UUID(_FOLDERS[name])
    g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
    out = ctypes.c_wchar_p()
    if shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) != 0:
        return None
    try:
        return Path(out.value)
    finally:
        ole32.CoTaskMemFree(out)


def combo(*keys: str) -> None:
    """Hold keys down in order and release in reverse, e.g. combo("win", "d")."""
    _need()
    for k in keys:
        user32.keybd_event(VK[k], 0, 0, 0)
    for k in reversed(keys):
        user32.keybd_event(VK[k], 0, KEYEVENTF_KEYUP, 0)
