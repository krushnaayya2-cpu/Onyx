"""Where the user's files are, and where Onyx is allowed to change things."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import config
from tools import winapi

USER_FOLDERS = ("desktop", "documents", "downloads", "pictures", "music", "videos")
# Spoken names (English/Hindi/Marathi) -> folder key
_ALIASES = {
    "desktop": "desktop", "डेस्कटॉप": "desktop",
    "documents": "documents", "document": "documents", "my documents": "documents", "डॉक्यूमेंट्स": "documents",
    "डॉक्युमेंट्स": "documents", "दस्तावेज़": "documents",
    "downloads": "downloads", "download": "downloads", "डाउनलोड": "downloads", "डाउनलोड्स": "downloads",
    "pictures": "pictures", "photos": "pictures", "पिक्चर्स": "pictures", "फोटो": "pictures",
    "music": "music", "songs": "music", "म्यूजिक": "music", "म्युझिक": "music",
    "videos": "videos", "video": "videos", "वीडियो": "videos", "व्हिडिओ": "videos",
    "home": "home", "user folder": "home",
}


def home() -> Path:
    return Path(os.path.expanduser("~"))


def user_folder(name: str) -> Optional[Path]:
    key = _ALIASES.get(name.strip().lower().rstrip("/\\"), None)
    if key is None:
        return None
    if key == "home":
        return home()
    return winapi.known_folder(key) or home() / key.capitalize()


def write_roots() -> list[Path]:
    roots = [Path(os.path.expanduser(r)) for r in config.WRITE_ROOTS] or [home()]
    return [r.resolve() for r in roots]


def search_roots() -> list[Path]:
    seen, out = set(), []
    for name in USER_FOLDERS:
        p = user_folder(name)
        if p and p.exists() and p.resolve() not in seen:
            seen.add(p.resolve())
            out.append(p)
    return out or [home()]


def resolve(path: str, default_folder: str = "documents") -> Path:
    """Turn what the model/user said into an absolute path.

    "~/x", "downloads/report.pdf", "Desktop", "C:\\data\\a.txt", "notes.txt"
    (relative names go into default_folder).
    """
    raw = str(path).strip().strip('"').strip("'")
    if not raw:
        raise ValueError("empty path")
    if raw == "~" or raw.startswith(("~/", "~\\")):
        raw = str(home()) + raw[1:]  # one definition of "home" everywhere
    p = Path(os.path.expandvars(raw))
    if p.is_absolute():
        return p
    parts = raw.replace("\\", "/").split("/")
    base = user_folder(parts[0])
    if base is not None:
        return base.joinpath(*parts[1:]) if len(parts) > 1 else base
    folder = user_folder(default_folder) or home()
    return folder / raw


def inside(path: Path, roots: list[Path]) -> bool:
    """True if path is in one of roots (after resolving .. and links)."""
    try:
        real = path.resolve()
    except OSError:
        return False
    for r in roots:
        try:
            real.relative_to(r)
            return True
        except ValueError:
            continue
    return False


def can_write(path: Path) -> bool:
    return inside(path, write_roots())
