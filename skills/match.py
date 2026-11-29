"""Finding the saved skill for a command, and its parameter values."""
from __future__ import annotations

import re
from typing import Optional

from skills import store
from skills.learn import norm
from skills.store import Skill


def _regex(template: str) -> re.Pattern:
    parts = re.split(r"(\{[^}]+\})", template)
    out = []
    for p in parts:
        if p.startswith("{") and p.endswith("}"):
            out.append(f"(?P<{p[1:-1]}>.+?)")
        else:
            out.append(re.escape(p))
    return re.compile("^" + "".join(out) + "$")


def find(command: str, include_retired: bool = False) -> Optional[tuple[Skill, dict]]:
    n = norm(command)
    best = None
    for s in store.load_all():
        if s.retired and not include_retired:
            continue
        for t in s.triggers:
            try:
                m = _regex(t).match(n)
            except re.error:
                continue
            if not m:
                continue
            params = {k: v.strip() for k, v in m.groupdict().items()}
            if any(not v or len(v.split()) > 8 for v in params.values()):
                continue
            # Prefer the most specific trigger (most literal text).
            score = len(re.sub(r"\{[^}]+\}", "", t))
            if best is None or score > best[2]:
                best = (s, params, score)
    return (best[0], best[1]) if best else None
