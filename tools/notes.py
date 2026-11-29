"""Notes (Phase 4 replaces this with full memory)."""
from __future__ import annotations

import sqlite3
import time

import config
from tools.registry import ToolResult, tool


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
