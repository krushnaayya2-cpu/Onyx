"""One SQLite file (data/onyx.db) for all memory. A short-lived connection per
call keeps it safe to use from the worker, scheduler and voice threads."""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from typing import Iterator

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY,
    created REAL NOT NULL,
    kind TEXT NOT NULL DEFAULT 'fact',      -- fact | note | task
    text TEXT NOT NULL,
    lang TEXT,
    source TEXT,                            -- the command that created it
    vec BLOB,                               -- float32 embedding, NULL until embedded
    vec_model TEXT
);
CREATE TABLE IF NOT EXISTS todos (
    id INTEGER PRIMARY KEY,
    created REAL NOT NULL,
    text TEXT NOT NULL,
    lang TEXT,
    done_at REAL
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY,
    created REAL NOT NULL,
    text TEXT NOT NULL,
    lang TEXT,
    kind TEXT NOT NULL DEFAULT 'reminder',  -- reminder | alarm
    due REAL NOT NULL,                      -- unix time of the next firing
    recur TEXT,                             -- NULL | daily | weekdays | weekly:N
    status TEXT NOT NULL DEFAULT 'pending', -- pending | ringing | done | missed | cancelled
    rings INTEGER NOT NULL DEFAULT 0,
    fired_at REAL
);
CREATE INDEX IF NOT EXISTS reminders_due ON reminders(status, due);
CREATE TABLE IF NOT EXISTS conversation (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    role TEXT NOT NULL,                     -- user | onyx
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS summary (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    updated REAL NOT NULL,
    text TEXT NOT NULL,
    upto INTEGER NOT NULL                   -- last conversation id included
);
"""

_init_lock = threading.Lock()
_ready: set[str] = set()


def _migrate(con: sqlite3.Connection) -> None:
    """Phase 1/2 kept notes in a 'notes' table: move them into memories once."""
    has_notes = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='notes'").fetchone()
    if has_notes:
        con.execute("INSERT INTO memories (created, kind, text) SELECT created, 'note', text FROM notes")
        con.execute("DROP TABLE notes")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = str(config.DB_PATH)
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        if path not in _ready:
            with _init_lock:
                if path not in _ready:
                    con.execute("PRAGMA journal_mode=WAL")
                    con.executescript(SCHEMA)
                    _migrate(con)
                    con.commit()
                    _ready.add(path)
        yield con
        con.commit()
    finally:
        con.close()
