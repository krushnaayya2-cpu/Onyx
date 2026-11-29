"""The few lines of memory the brain sees with each request.

Only memories relevant to this command (by meaning) are included, never the
whole store, plus the date/time (for "tomorrow", "in an hour") and the
running conversation summary.
"""
from __future__ import annotations

import datetime as dt

import config
from memory import conversation, notes


def build(text: str, now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now()
    lines = [f"Now: {now:%A %d %B %Y, %I:%M %p}"]
    try:
        found = notes.search(text, limit=config.MEMORY_TOP_K, min_score=config.MEMORY_MIN_SCORE)
    except Exception:
        found = []
    if found:
        lines.append("You remember (use only if relevant):")
        for m in found:
            when = dt.datetime.fromtimestamp(m.created)
            lines.append(f"- [{when:%d %b %Y}] {m.text}")
    s = conversation.summary()
    if s:
        lines.append(f"Earlier conversation: {s}")
    return "\n".join(lines)
