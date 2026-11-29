"""A simple to-do list."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

from memory import db
from voice.text import normalize, similar


@dataclass
class Todo:
    id: int
    text: str
    created: float
    done_at: Optional[float] = None


def add(text: str, lang: Optional[str] = None) -> Todo:
    text = " ".join(str(text).split())
    with db.connect() as con:
        row = con.execute("SELECT id, created FROM todos WHERE text = ? AND done_at IS NULL", (text,)).fetchone()
        if row:
            return Todo(row["id"], text, row["created"])
        cur = con.execute("INSERT INTO todos (created, text, lang) VALUES (?, ?, ?)", (time.time(), text, lang))
        return Todo(cur.lastrowid, text, time.time())


def pending() -> list[Todo]:
    with db.connect() as con:
        rows = con.execute("SELECT id, text, created FROM todos WHERE done_at IS NULL ORDER BY created").fetchall()
    return [Todo(r["id"], r["text"], r["created"]) for r in rows]


def find(text: str) -> Optional[Todo]:
    """The open to-do that best matches what was said."""
    q = normalize(text)
    best, score = None, 0.0
    for t in pending():
        n = normalize(t.text)
        s = 1.0 if q == n else (0.9 if q and (q in n or n in q) else similar(q, n))
        if s > score:
            best, score = t, s
    return best if score >= 0.6 else None


def complete(todo_id: int) -> None:
    with db.connect() as con:
        con.execute("UPDATE todos SET done_at = ? WHERE id = ?", (time.time(), todo_id))


def remove(todo_id: int) -> None:
    with db.connect() as con:
        con.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
