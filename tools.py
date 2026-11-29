"""Tools Onyx can call. Register with @tool; the docstring is shown to the model.

(Phase 2 splits this into a tools/ package; the @tool interface stays the same.)
"""
from __future__ import annotations

import inspect
import logging
import os
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

import config
from voice.text import normalize, similar

log = logging.getLogger("onyx.tools")


@dataclass
class ToolResult:
    ok: bool
    message: str  # short English result for logs / the model
    data: Any = None


@dataclass
class Tool:
    name: str
    func: Callable[..., ToolResult]
    doc: str
    params: list[str]


TOOLS: dict[str, Tool] = {}


def tool(func: Callable[..., ToolResult]) -> Callable[..., ToolResult]:
    params = [p for p in inspect.signature(func).parameters]
    doc = " ".join((func.__doc__ or "").split())
    TOOLS[func.__name__] = Tool(func.__name__, func, doc, params)
    return func


def describe_tools() -> str:
    """One line per tool for the system prompt."""
    return "\n".join(f"- {t.name}({', '.join(t.params)}): {t.doc}" for t in TOOLS.values())


def run_tool(name: Optional[str], args: Optional[dict]) -> Optional[ToolResult]:
    if not name:
        return None
    t = TOOLS.get(name)
    if t is None:
        return ToolResult(False, f"unknown tool '{name}'")
    args = args if isinstance(args, dict) else {}
    args = {k: v for k, v in args.items() if k in t.params}  # ignore invented args
    try:
        result = t.func(**args)
    except TypeError as e:
        result = ToolResult(False, f"bad arguments for {name}: {e}")
    except Exception as e:  # a tool must never crash the assistant
        log.exception("tool %s failed", name)
        result = ToolResult(False, f"{name} failed: {e}")
    log.info("tool %s(%s) -> %s %s", name, args, result.ok, result.message)
    return result


# --- apps ----------------------------------------------------------------------

def find_app(name: str) -> Optional[str]:
    """Map a spoken name ("नोटपैड", "note pad", "Notepad.") to an APPS key."""
    n = normalize(name).replace(" ", "")
    if not n:
        return None
    best, score = None, 0.0
    for key, app in config.APPS.items():
        for alias in [key, *app.get("aliases", [])]:
            a = normalize(alias).replace(" ", "")
            s = 1.0 if a == n else similar(a, n)
            if s > score:
                best, score = key, s
    return best if score >= 0.8 else None


def _launch(target: str) -> None:
    """Start an allowlisted target without a shell."""
    if sys.platform == "win32":
        os.startfile(target)  # resolves App Paths (chrome.exe) and URIs (ms-settings:)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-a", target])
    else:
        subprocess.Popen([target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


launcher: Callable[[str], None] = _launch  # tests swap this out


@tool
def open_app(name: str) -> ToolResult:
    """Open an application by name. Only apps in the allowlist can be opened."""
    key = find_app(str(name))
    if key is None:
        return ToolResult(False, f"'{name}' is not in my app list")
    try:
        launcher(config.APPS[key]["target"])
    except (OSError, FileNotFoundError) as e:
        return ToolResult(False, f"could not start {key}: {e}")
    return ToolResult(True, f"opened {key}", key)


# --- notes ---------------------------------------------------------------------

def _db() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.DB_PATH)
    con.execute("CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, created REAL, text TEXT)")
    return con


@tool
def remember(text: str) -> ToolResult:
    """Save a note or fact the user asks you to remember."""
    text = str(text).strip()
    if not text:
        return ToolResult(False, "nothing to remember")
    with _db() as con:
        con.execute("INSERT INTO notes (created, text) VALUES (?, ?)", (time.time(), text))
    return ToolResult(True, "saved")


def recent_notes(limit: int = 5) -> list[str]:
    with _db() as con:
        rows = con.execute("SELECT text FROM notes ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [r[0] for r in rows]
