"""What was said, and a short running summary of it (survives restarts).

The summary is rewritten by the local model every SUMMARY_EVERY turns, in the
background, and goes into the brain's prompt so Onyx keeps the thread of a
conversation without sending the whole history.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

import config
from memory import db
from safety.sensitive import redact

log = logging.getLogger("onyx.memory")

Summarizer = Callable[[str, str], Optional[str]]  # (old summary, new turns) -> new summary
_busy = threading.Lock()


def log_turn(role: str, text: str) -> None:
    text = redact(" ".join(str(text).split()))
    if text:
        with db.connect() as con:
            con.execute("INSERT INTO conversation (ts, role, text) VALUES (?, ?, ?)", (time.time(), role, text))


def summary() -> str:
    with db.connect() as con:
        r = con.execute("SELECT text FROM summary WHERE id = 1").fetchone()
    return r["text"] if r else ""


def _pending() -> tuple[int, list]:
    with db.connect() as con:
        r = con.execute("SELECT upto FROM summary WHERE id = 1").fetchone()
        upto = r["upto"] if r else 0
        rows = con.execute("SELECT id, role, text FROM conversation WHERE id > ? ORDER BY id", (upto,)).fetchall()
    return upto, rows


def maybe_summarize(summarizer: Summarizer, force: bool = False, background: bool = True) -> None:
    _, rows = _pending()
    if not rows or (len(rows) < config.SUMMARY_EVERY and not force):
        return
    if background:
        threading.Thread(target=_summarize, args=(summarizer,), name="summary", daemon=True).start()
    else:
        _summarize(summarizer)


def _summarize(summarizer: Summarizer) -> None:
    if not _busy.acquire(blocking=False):
        return
    try:
        _, rows = _pending()
        if not rows:
            return
        turns = "\n".join(f"{'User' if r['role'] == 'user' else 'Onyx'}: {r['text']}" for r in rows)
        new = summarizer(summary(), turns)
        if not new:
            return
        new = redact(new.strip())[: config.SUMMARY_MAX_CHARS]
        with db.connect() as con:
            con.execute("INSERT INTO summary (id, updated, text, upto) VALUES (1, ?, ?, ?) "
                        "ON CONFLICT(id) DO UPDATE SET updated = excluded.updated, text = excluded.text, "
                        "upto = excluded.upto", (time.time(), new, rows[-1]["id"]))
    except Exception:
        log.exception("summary update failed")
    finally:
        _busy.release()


def recent(limit: int = 20) -> list[tuple[str, str]]:
    with db.connect() as con:
        rows = con.execute("SELECT role, text FROM conversation ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [(r["role"], r["text"]) for r in reversed(rows)]
