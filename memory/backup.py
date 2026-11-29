"""Export everything Onyx remembers to JSON, and wipe it (after a backup)."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Optional

import config
from memory import db

TABLES = {
    "memories": "SELECT id, created, kind, text, lang, source FROM memories ORDER BY id",
    "todos": "SELECT * FROM todos ORDER BY id",
    "reminders": "SELECT * FROM reminders ORDER BY id",
    "conversation": "SELECT * FROM conversation ORDER BY id",
    "summary": "SELECT * FROM summary",
}


def export(path: Optional[Path] = None) -> Path:
    data = {"exported": dt.datetime.now().isoformat(timespec="seconds"), "format": "onyx-memory-1"}
    with db.connect() as con:
        for name, sql in TABLES.items():
            data[name] = [dict(r) for r in con.execute(sql).fetchall()]
    if path is None:
        folder = config.DATA_DIR / "exports"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"onyx-memory-{dt.datetime.now():%Y-%m-%d_%H-%M-%S}.json"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def wipe() -> Path:
    """Erase all memory. A backup is written first, just in case."""
    backup = export(config.DATA_DIR / "backups" / f"before-wipe-{dt.datetime.now():%Y-%m-%d_%H-%M-%S}.json")
    with db.connect() as con:
        for name in TABLES:
            con.execute(f"DELETE FROM {name}")
    return backup


def counts() -> dict[str, int]:
    with db.connect() as con:
        return {n: con.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0] for n in TABLES}
