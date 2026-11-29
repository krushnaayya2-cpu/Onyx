"""Open, close and switch between apps.

Openable apps = the allowlist in config.APPS, plus (if ALLOW_START_MENU_APPS)
the shortcuts in your Start Menu, i.e. things you installed yourself.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import config
from tools import winapi
from tools.registry import ToolResult, tool
from voice.text import normalize, similar


@dataclass
class App:
    key: str  # allowlist key, or the shortcut name
    target: str  # what to launch
    names: list[str]  # names it can be called by
    exe: str = ""  # process name if known, e.g. "notepad.exe"


_SKIP_SHORTCUTS = ("uninstall", "readme", "read me", "help", "documentation", "website", "release notes",
                   "license", "manual", "support")
_cache: tuple[float, list[App]] = (0.0, [])


def start_menu_dirs() -> list[Path]:
    dirs = []
    for env, sub in (("ProgramData", "Microsoft/Windows/Start Menu/Programs"),
                     ("APPDATA", "Microsoft/Windows/Start Menu/Programs")):
        base = os.environ.get(env)
        if base:
            dirs.append(Path(base) / sub)
    return dirs


def start_menu_apps(dirs: Optional[list[Path]] = None) -> list[App]:
    """Shortcuts in the Start Menu (cached for 5 minutes)."""
    global _cache
    if dirs is None and time.monotonic() - _cache[0] < 300 and _cache[1]:
        return _cache[1]
    apps, seen = [], set()
    for d in dirs if dirs is not None else start_menu_dirs():
        if not d.exists():
            continue
        for p in d.rglob("*"):
            if p.suffix.lower() not in (".lnk", ".url", ".appref-ms"):
                continue
            name = p.stem
            low = name.lower()
            if any(s in low for s in _SKIP_SHORTCUTS) or low in seen:
                continue
            seen.add(low)
            apps.append(App(name, str(p), [name]))
    if dirs is None:
        _cache = (time.monotonic(), apps)
    return apps


def known_apps() -> list[App]:
    apps = [App(k, v["target"], [k, *v.get("aliases", [])], v.get("exe") or _exe_of(v["target"]))
            for k, v in config.APPS.items()]
    if config.ALLOW_START_MENU_APPS:
        apps += start_menu_apps()
    return apps


def _exe_of(target: str) -> str:
    return target.lower() if target.lower().endswith(".exe") else ""


def _key(s: str) -> str:
    return normalize(s).replace(" ", "")


def find(name: str) -> Optional[App]:
    """Best app for a spoken name ("नोटपैड", "note pad", "word"), or None."""
    n = _key(str(name))
    if not n:
        return None
    best, score = None, 0.0
    for app in known_apps():
        for alias in app.names:
            a = _key(alias)
            if not a:
                continue
            s = 1.0 if a == n else similar(a, n)
            if s < 0.8 and len(n) >= 3:
                # A whole word of the name ("word" -> "Microsoft Word") or a
                # clear prefix ("visual studio" -> "Visual Studio Code").
                words = [_key(w) for w in alias.split()]
                if n in words or (len(n) >= 4 and a.startswith(n) and len(n) >= 0.6 * len(a)):
                    s = 0.82
            if s > score:
                best, score = app, s
    return best if score >= 0.8 else None


def find_app(name: str) -> Optional[str]:
    """Allowlist key / shortcut name for a spoken app name (used by intents)."""
    app = find(name)
    return app.key if app else None


def _launch(target: str) -> None:
    """Start an allowlisted target without a shell."""
    if sys.platform == "win32":
        os.startfile(target)  # resolves App Paths (chrome.exe), URIs (ms-settings:) and .lnk
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-a", target])
    else:
        subprocess.Popen([target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


launcher: Callable[[str], None] = _launch  # tests swap this out


def windows_of(name: str) -> list:
    """Open windows that belong to an app, front-most first."""
    app = find(name)
    names = {_key(n) for n in (app.names if app else [name]) if _key(n)}
    exe = app.exe if app else ""
    out = []
    for w in winapi.list_windows():
        stem = _key(w.exe.rsplit(".", 1)[0]) if w.exe else ""
        title = _key(w.title)
        if (exe and w.exe == exe) or (stem and stem in names) or any(len(n) >= 4 and n in title for n in names):
            out.append(w)
    return out


@tool
def open_app(name: str) -> ToolResult:
    """Open an app by name (allowlisted apps and apps in the Start Menu)."""
    app = find(name)
    if app is None:
        return ToolResult(False, f"'{name}' is not an app I know")
    try:
        launcher(app.target)
    except OSError as e:
        return ToolResult(False, f"could not start {app.key}: {e}")
    return ToolResult(True, f"opened {app.key}", app.key)


@tool
def close_app(name: str) -> ToolResult:
    """Close an app's windows (it will still ask to save unsaved work)."""
    wins = windows_of(name)
    if not wins:
        return ToolResult(False, f"{name} is not open")
    for w in wins:
        winapi.close(w.hwnd)
    return ToolResult(True, f"closed {len(wins)} window(s) of {name}", len(wins))


@tool
def switch_to_app(name: str) -> ToolResult:
    """Bring an open app to the front (opens it if it isn't running)."""
    wins = windows_of(name)
    if not wins:
        r = open_app(name)
        return ToolResult(r.ok, (f"{name} was not open, so I opened it" if r.ok else r.message), r.data)
    winapi.focus(wins[0].hwnd)
    return ToolResult(True, f"switched to {wins[0].title}")


@tool(info=True)
def list_open_apps() -> ToolResult:
    """List the windows that are open right now."""
    wins = winapi.list_windows()
    titles = [w.title for w in wins[:15]]
    return ToolResult(True, "open windows: " + "; ".join(titles) if titles else "no windows are open", titles)
