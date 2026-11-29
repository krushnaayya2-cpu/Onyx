"""Find, open, read, create, move, rename and delete files and folders.

Safety:
- Reading/opening works anywhere you can read.
- Creating, moving, renaming and deleting only inside WRITE_ROOTS (your user folder).
- Nothing is ever overwritten.
- Delete always goes to the Recycle Bin and always needs a spoken "yes".
- Opening a program or script (.exe, .bat, .ps1, ...) needs a "yes" too.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import config
from tools import paths
from tools.registry import ToolResult, tool
from voice.text import normalize, similar

TEXT_EXTS = {".txt", ".md", ".csv", ".json", ".log", ".py", ".ini", ".cfg", ".yaml", ".yml", ".xml",
             ".html", ".htm", ".js", ".ts", ".css", ".bat", ".ps1", ".toml", ".srt", ".tsv"}


def _launch(target: str) -> None:
    import tools.apps
    tools.apps.launcher(target)  # looked up at call time so tests can swap it


def _short(p: Path) -> str:
    """Path relative to home when possible: shorter for the model to read."""
    try:
        return "~/" + p.resolve().relative_to(paths.home().resolve()).as_posix()
    except ValueError:
        return str(p)


def _score(query: str, name: str) -> float:
    q, n = normalize(query), normalize(name)
    stem = normalize(Path(name).stem)
    if not q:
        return 0.0
    if q == n or q == stem:
        return 1.0
    if q in n:
        return 0.9
    words = q.split()
    if words and all(w in n for w in words):
        return 0.85
    return similar(q, stem)


def search(query: str, roots: list[Path], folders_only: bool = False) -> list[tuple[float, Path]]:
    """Walk roots breadth-first, scoring names; bounded by count and time."""
    hits: list[tuple[float, Path]] = []
    deadline = time.monotonic() + config.FILE_SEARCH_SECONDS
    seen = 0
    queue = list(roots)
    while queue and seen < config.FILE_SEARCH_MAX_ENTRIES and time.monotonic() < deadline:
        d = queue.pop(0)
        try:
            with os.scandir(d) as it:
                for e in it:
                    seen += 1
                    name = e.name
                    if name.startswith(".") or name.startswith("~$"):
                        continue
                    try:
                        is_dir = e.is_dir(follow_symlinks=False)
                    except OSError:
                        continue
                    if is_dir:
                        if name.lower() not in config.FILE_SKIP_DIRS:
                            queue.append(Path(e.path))
                    elif folders_only:
                        continue
                    if folders_only and not is_dir:
                        continue
                    s = _score(query, name)
                    if s >= 0.75:
                        hits.append((s, Path(e.path)))
        except OSError:
            continue
    # Best match first; among equals, the most recently changed.
    def mtime(p: Path) -> float:
        try:
            return p.stat().st_mtime
        except OSError:
            return 0.0
    hits.sort(key=lambda h: (-h[0], -mtime(h[1])))
    return hits


def _locate(path: str) -> Path:
    """A path, or a bare name to look up in the user folders."""
    p = paths.resolve(path)
    if p.exists():
        return p
    if os.sep not in path and "/" not in path:
        hits = search(path, paths.search_roots())
        if hits:
            return hits[0][1]
    raise FileNotFoundError(f"can't find '{path}'")


@tool(info=True)
def find_files(name: str, folder: str = "") -> ToolResult:
    """Search the user's folders (Desktop, Documents, Downloads...) for files or folders by name."""
    roots = [paths.resolve(folder)] if folder else paths.search_roots()
    roots = [r for r in roots if r.exists()]
    if not roots:
        return ToolResult(False, f"folder '{folder}' not found")
    hits = search(name, roots)[: config.WEB_RESULTS]
    if not hits:
        return ToolResult(True, f"no files named like '{name}'", [])
    found = [_short(p) + ("/" if p.is_dir() else "") for _, p in hits]
    return ToolResult(True, f"found {len(found)}: " + "; ".join(found), [str(p) for _, p in hits])


def _is_program(args: dict) -> bool:
    try:
        return _locate(str(args.get("path", ""))).suffix.lower() in config.EXECUTABLE_EXTS
    except (FileNotFoundError, ValueError):
        return False


@tool(confirm="run the program {path}", needs_confirm=_is_program)
def open_file(path: str) -> ToolResult:
    """Open a file or folder with its normal app (a full path, or just its name)."""
    p = _locate(path)
    _launch(str(p))
    return ToolResult(True, f"opened {_short(p)}", str(p))


@tool(info=True)
def read_file(path: str) -> ToolResult:
    """Read the beginning of a text file so you can summarise or answer questions about it."""
    p = _locate(path)
    if p.is_dir():
        items = sorted(x.name + ("/" if x.is_dir() else "") for x in p.iterdir())[:40]
        return ToolResult(True, f"folder {_short(p)} contains: " + ", ".join(items), items)
    if p.suffix.lower() not in TEXT_EXTS and p.stat().st_size > 0:
        with p.open("rb") as f:
            if b"\0" in f.read(2048):
                return ToolResult(False, f"{p.name} is not a text file")
    text = p.read_text(encoding="utf-8", errors="replace")
    cut = len(text) > config.READ_MAX_CHARS
    return ToolResult(True, f"{p.name}{' (beginning)' if cut else ''}:\n{text[:config.READ_MAX_CHARS]}", str(p))


def _writable(p: Path) -> None:
    if not paths.can_write(p):
        raise PermissionError(f"I only change files inside {', '.join(map(str, paths.write_roots()))}")


@tool
def create_file(name: str, folder: str = "documents", text: str = "") -> ToolResult:
    """Create a new text file (in Documents unless a folder is given), optionally with text in it."""
    has_dir = "/" in name or "\\" in name or Path(name).is_absolute()
    p = paths.resolve(name) if has_dir else paths.resolve(folder or "documents") / name
    if not p.suffix:
        p = p.with_suffix(".txt")
    _writable(p)
    if p.exists():
        return ToolResult(False, f"{_short(p)} already exists; I won't overwrite it")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(text), encoding="utf-8")
    return ToolResult(True, f"created {_short(p)}", str(p))


@tool
def create_folder(name: str, folder: str = "documents") -> ToolResult:
    """Create a new folder (in Documents unless another folder is given)."""
    p = paths.resolve(folder) / name if folder else paths.resolve(name)
    _writable(p)
    if p.exists():
        return ToolResult(False, f"{_short(p)} already exists")
    p.mkdir(parents=True)
    return ToolResult(True, f"created folder {_short(p)}", str(p))


@tool
def move_file(path: str, destination: str) -> ToolResult:
    """Move a file or folder into another folder (e.g. destination "desktop")."""
    src = _locate(path)
    dest_dir = paths.resolve(destination)
    if not dest_dir.is_dir():
        return ToolResult(False, f"folder '{destination}' doesn't exist")
    dest = dest_dir / src.name
    _writable(src)
    _writable(dest)
    if dest.exists():
        return ToolResult(False, f"{_short(dest)} already exists; I won't overwrite it")
    shutil.move(str(src), str(dest))
    return ToolResult(True, f"moved {src.name} to {_short(dest_dir)}", str(dest))


@tool
def rename_file(path: str, new_name: str) -> ToolResult:
    """Rename a file or folder (keeps its extension if the new name has none)."""
    src = _locate(path)
    new_name = Path(str(new_name)).name  # a name, not a path: no moving via rename
    if not new_name:
        return ToolResult(False, "new name is empty")
    if src.is_file() and not Path(new_name).suffix:
        new_name += src.suffix
    dest = src.with_name(new_name)
    _writable(src)
    if dest.exists():
        return ToolResult(False, f"{new_name} already exists; I won't overwrite it")
    src.rename(dest)
    return ToolResult(True, f"renamed {src.name} to {new_name}", str(dest))


def _recycle(p: Path) -> None:
    from send2trash import send2trash
    send2trash(str(p))


recycler = _recycle  # tests can swap this


@tool(confirm="move {path} to the Recycle Bin")
def delete_file(path: str) -> ToolResult:
    """Move a file or folder to the Recycle Bin (always asks the user first)."""
    p = _locate(path)
    _writable(p)
    recycler(p)
    return ToolResult(True, f"moved {p.name} to the Recycle Bin", str(p))
