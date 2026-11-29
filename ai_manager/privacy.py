"""What must never go to a cloud model.

Private if: the request contains a secret (password, OTP, card...), or a file
is in PRIVATE_PATHS, or a file/folder is named private/confidential (also
Hindi/Marathi), or a folder holds a ".private" marker file, or a text file
contains secrets. Private tasks run on the local model only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

import config
from ai_manager.base import Attachment
from safety import sensitive

_NAME = re.compile(r"private|confidential|personal|secret|निजी|गोपनीय|खाजगी|वैयक्तिक", re.IGNORECASE)


def _marked_file() -> Path:
    return config.DATA_DIR / "private_paths.json"


def marked() -> list[str]:
    try:
        return json.loads(_marked_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def mark(path: str) -> None:
    """Remember a file or folder as private (never sent to cloud models)."""
    items = marked()
    p = str(Path(path).resolve())
    if p not in items:
        items.append(p)
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        _marked_file().write_text(json.dumps(items, indent=2), encoding="utf-8")


def path_is_private(path: str) -> bool:
    p = Path(path).resolve()
    roots = [Path(x).expanduser().resolve() for x in config.PRIVATE_PATHS] + [Path(x) for x in marked()]
    for r in roots:
        if p == r or r in p.parents:
            return True
    # Names only count inside the user's own folders: a parent folder above home
    # (e.g. "D:\\Personal Backups\\...") shouldn't make every file private.
    from tools import paths
    home = paths.home().resolve()
    for part in [p, *p.parents]:
        if part == home or home not in part.parents:
            break
        if _NAME.search(part.name):
            return True
        try:
            if part.is_dir() and (part / ".private").exists():
                return True
        except OSError:
            pass
    return False


def reason(prompt: str, paths: list[str], files: list[Attachment]) -> Optional[str]:
    """Why this task must stay on the PC, or None if it may go to the cloud."""
    if sensitive.contains(prompt):
        return "the request contains a password, code or bank detail"
    for p in paths:
        if p != "screen" and path_is_private(p):
            return f"{Path(p).name} is marked private"
    for f in files:
        if f.text and sensitive.contains(f.text[:200_000]):
            return f"{f.name} contains passwords or bank details"
    return None
