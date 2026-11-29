"""Minimize, maximize, restore, close, snap and switch windows."""
from __future__ import annotations

from tools import apps, winapi
from tools.registry import ToolResult, tool

ACTIONS = ("minimize", "maximize", "restore", "close", "snap_left", "snap_right", "snap_top", "snap_bottom",
           "focus", "minimize_all")
_SYNONYMS = {
    "min": "minimize", "minimise": "minimize", "hide": "minimize",
    "max": "maximize", "maximise": "maximize", "fullscreen": "maximize", "full screen": "maximize",
    "unminimize": "restore", "show": "restore", "normal": "restore",
    "left": "snap_left", "right": "snap_right", "top": "snap_top", "bottom": "snap_bottom",
    "snap left": "snap_left", "snap right": "snap_right", "switch": "focus", "bring": "focus",
    "show desktop": "minimize_all", "desktop": "minimize_all",
}


def _target(app: str):
    if app:
        wins = apps.windows_of(app)
        return wins[0] if wins else None
    fg = winapi.foreground()
    if fg is None:
        return None
    for w in winapi.list_windows():
        if w.hwnd == fg:
            return w
    return None


def snap_rect(work: tuple[int, int, int, int], side: str) -> tuple[int, int, int, int]:
    left, top, right, bottom = work
    midx, midy = (left + right) // 2, (top + bottom) // 2
    return {
        "snap_left": (left, top, midx, bottom),
        "snap_right": (midx, top, right, bottom),
        "snap_top": (left, top, right, midy),
        "snap_bottom": (left, midy, right, bottom),
    }[side]


@tool
def window_action(action: str, app: str = "") -> ToolResult:
    """Do something to a window: minimize, maximize, restore, close, snap_left, snap_right, snap_top,
    snap_bottom, focus, or minimize_all. Without app it acts on the window in front."""
    a = str(action).strip().lower().replace("-", "_")
    a = _SYNONYMS.get(a, a)
    if a not in ACTIONS:
        return ToolResult(False, f"unknown window action '{action}'")
    if a == "minimize_all":
        winapi.combo("win", "d")
        return ToolResult(True, "showing the desktop")
    w = _target(app)
    if w is None:
        return ToolResult(False, f"{app} is not open" if app else "no window is in front")
    h = w.hwnd
    if a == "minimize":
        winapi.show(h, winapi.SW_MINIMIZE)
    elif a == "maximize":
        winapi.show(h, winapi.SW_MAXIMIZE)
    elif a == "restore":
        winapi.show(h, winapi.SW_RESTORE)
    elif a == "close":
        winapi.close(h)
    elif a == "focus":
        winapi.focus(h)
    else:
        winapi.show(h, winapi.SW_RESTORE)  # a maximized window can't be moved
        winapi.move(h, *snap_rect(winapi.work_area(h), a))
        winapi.focus(h)
    return ToolResult(True, f"{a.replace('_', ' ')}: {w.title}")
