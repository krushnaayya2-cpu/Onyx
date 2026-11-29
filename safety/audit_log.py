"""Every action Onyx takes (or refuses) is one JSON line in
data/logs/audit-YYYY-MM.jsonl: time, command, tool, args, decision, result.

Secrets are redacted before anything is written.
"""
from __future__ import annotations

import datetime as dt
import json
import threading
from pathlib import Path
from typing import Any, Optional

import config
from safety import context
from safety.sensitive import redact, redact_any

_lock = threading.Lock()


def path(when: Optional[dt.datetime] = None) -> Path:
    when = when or dt.datetime.now()
    return config.LOG_DIR / f"audit-{when:%Y-%m}.jsonl"


def _cut(value: Any, n: int) -> Any:
    if isinstance(value, str) and len(value) > n:
        return value[:n] + "…"
    if isinstance(value, dict):
        return {k: _cut(v, n) for k, v in value.items()}
    if isinstance(value, list):
        return [_cut(v, n) for v in value]
    return value


def write(event: str, **fields: Any) -> None:
    """Append one entry. Never raises: a full disk must not stop Onyx."""
    command, source = context.command()
    entry = {"time": dt.datetime.now().isoformat(timespec="seconds"), "event": event,
             "command": redact(command), "source": source}
    entry.update(_cut(redact_any(fields), config.AUDIT_ARG_CHARS))
    try:
        config.LOG_DIR.mkdir(parents=True, exist_ok=True)
        with _lock, open(path(), "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    except OSError:
        pass


def action(tool: str, args: dict, category: str, decision: str, ok: Optional[bool] = None,
           result: str = "") -> None:
    """decision: allowed | confirmed | declined | blocked | stopped"""
    write("action", tool=tool, args=args, category=category, decision=decision, ok=ok, result=result)


def read(limit: int = 50) -> list[dict]:
    """Most recent entries (newest last), for tests and a future log viewer."""
    p = path()
    if not p.exists():
        return []
    lines = p.read_text(encoding="utf-8").splitlines()[-limit:]
    return [json.loads(l) for l in lines if l.strip()]
