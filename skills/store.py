"""Skill files: data/skills/<slug>.json, one readable JSON file per skill."""
from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

import config


@dataclass
class Skill:
    name: str  # e.g. "open my {name}"
    description: str
    triggers: list[str]  # templates: "open my {name}", "मेरा {name} खोलो"
    params: list[str]
    steps: list[dict]  # {"tool": ..., "args": {...}} with {param} / {stepN} placeholders
    examples: list[str] = field(default_factory=list)  # commands it was learned from
    languages: list[str] = field(default_factory=list)
    say: str = ""  # what was said the first time (used when the parameters are the same)
    say_params: dict = field(default_factory=dict)
    retired: bool = False  # "do it differently next time": plan afresh, then replace the steps
    avoid: list[str] = field(default_factory=list)  # approaches the user didn't want
    stats: dict = field(default_factory=lambda: {"uses": 0, "successes": 0, "failures": 0, "learned_seconds": 0.0,
                                                 "replay_seconds": 0.0})
    created: str = ""
    updated: str = ""
    last_used: str = ""
    file: str = ""  # where it is stored (not saved in the file)


def folder() -> Path:
    return config.DATA_DIR / "skills"


def slug(text: str) -> str:
    t = unicodedata.normalize("NFC", text.lower())
    t = re.sub(r"[{}]", "", t)
    t = re.sub(r"[^\w]+", "-", t, flags=re.UNICODE).strip("-")
    return t[:60] or "skill"


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def save(skill: Skill) -> Skill:
    folder().mkdir(parents=True, exist_ok=True)
    if not skill.file:
        base, n = slug(skill.name), 1
        p = folder() / f"{base}.json"
        while p.exists():
            n += 1
            p = folder() / f"{base}-{n}.json"
        skill.file = str(p)
    skill.updated = now()
    skill.created = skill.created or skill.updated
    data = asdict(skill)
    data.pop("file")
    Path(skill.file).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return skill


def load_all() -> list[Skill]:
    out = []
    if not folder().exists():
        return out
    for p in sorted(folder().glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            data["file"] = str(p)
            out.append(Skill(**{k: v for k, v in data.items() if k in Skill.__dataclass_fields__}))
        except (ValueError, TypeError):
            continue  # a hand-edited file with a mistake: skip it, don't crash
    return out


def delete(skill: Skill) -> None:
    Path(skill.file).unlink(missing_ok=True)


def find_by_name(name: str) -> Optional[Skill]:
    from voice.text import normalize, similar
    n = normalize(name)
    best, score = None, 0.0
    for s in load_all():
        cand = max(similar(n, normalize(s.name)), *(similar(n, normalize(e)) for e in s.examples or [""]))
        if n and (n in normalize(s.name) or any(n in normalize(e) for e in s.examples)):
            cand = max(cand, 0.9)
        if cand > score:
            best, score = s, cand
    return best if score >= 0.6 else None


def last_used() -> Optional[Skill]:
    skills = [s for s in load_all() if s.last_used or s.created]
    return max(skills, key=lambda s: s.last_used or s.created, default=None)
