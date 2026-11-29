import os

import pytest

from tools import TOOLS, files, run_tool

YES = lambda tool, args, q: True  # noqa: E731
NO = lambda tool, args, q: False  # noqa: E731


@pytest.fixture
def tree(home):
    (home / "Documents" / "Resume 2026.pdf").write_bytes(b"%PDF")
    (home / "Documents" / "notes.txt").write_text("Buy milk.\nCall Ravi at 6.", encoding="utf-8")
    (home / "Documents" / "Projects" / "onyx").mkdir(parents=True)
    (home / "Downloads" / "resume_old.docx").write_bytes(b"PK\0\0")
    (home / "Downloads" / "setup.exe").write_bytes(b"MZ\0\0")
    (home / "AppData" / "Local").mkdir(parents=True)
    (home / "AppData" / "Local" / "resume_cache.txt").write_text("x")  # must be skipped
    return home


def test_find_files_by_meaning_of_name(tree):
    r = run_tool("find_files", {"name": "resume"})
    assert r.ok and TOOLS["find_files"].info
    names = [os.path.basename(p) for p in r.data]
    assert set(names) == {"Resume 2026.pdf", "resume_old.docx"}  # AppData is skipped
    assert "~/Documents/Resume 2026.pdf" in r.message


def test_find_files_in_one_folder_and_nothing_found(tree):
    r = run_tool("find_files", {"name": "resume", "folder": "downloads"})
    assert [os.path.basename(p) for p in r.data] == ["resume_old.docx"]
    assert run_tool("find_files", {"name": "tax return 1999"}).data == []


def test_open_file_by_name_and_path(tree, launched):
    assert run_tool("open_file", {"path": "notes.txt"}).ok
    assert run_tool("open_file", {"path": "~/Documents/Projects"}).ok
    assert launched == [str(tree / "Documents" / "notes.txt"), str(tree / "Documents" / "Projects")]
    assert not run_tool("open_file", {"path": "nothing-like-this.xyz"}).ok


def test_opening_a_program_needs_confirmation(tree, launched):
    r = run_tool("open_file", {"path": "downloads/setup.exe"}, confirm=None)
    assert not r.ok and "cancelled" in r.message and launched == []
    asked = []
    r = run_tool("open_file", {"path": "downloads/setup.exe"}, confirm=lambda t, a, q: asked.append(q) or True)
    assert r.ok and asked == ["run the program downloads/setup.exe"]
    # ordinary files don't ask
    assert run_tool("open_file", {"path": "notes.txt"}, confirm=NO).ok


def test_read_file(tree):
    r = run_tool("read_file", {"path": "notes.txt"})
    assert r.ok and "Call Ravi at 6." in r.message
    assert run_tool("read_file", {"path": "documents"}).message.startswith("folder")
    assert not run_tool("read_file", {"path": "downloads/setup.exe"}).ok  # binary


def test_read_file_is_cut(tree, monkeypatch):
    import config
    monkeypatch.setattr(config, "READ_MAX_CHARS", 10)
    (tree / "Documents" / "long.txt").write_text("a" * 100)
    r = run_tool("read_file", {"path": "long.txt"})
    assert "(beginning)" in r.message and "a" * 11 not in r.message


def test_create_file_and_folder_never_overwrite(tree):
    r = run_tool("create_file", {"name": "shopping", "text": "eggs"})
    assert r.ok and (tree / "Documents" / "shopping.txt").read_text() == "eggs"
    assert not run_tool("create_file", {"name": "shopping.txt", "text": "NEW"}).ok
    assert (tree / "Documents" / "shopping.txt").read_text() == "eggs"
    assert run_tool("create_file", {"name": "todo.md", "folder": "desktop"}).ok
    assert (tree / "Desktop" / "todo.md").exists()
    assert run_tool("create_folder", {"name": "Taxes", "folder": "documents"}).ok
    assert (tree / "Documents" / "Taxes").is_dir()


def test_writing_outside_user_folder_is_refused(tree, tmp_path):
    outside = tmp_path / "system"
    outside.mkdir()
    (outside / "important.ini").write_text("x")
    for name, args in [
        ("create_file", {"name": str(outside / "evil.txt")}),
        ("create_file", {"name": "../../system/evil.txt"}),  # path traversal
        ("rename_file", {"path": str(outside / "important.ini"), "new_name": "gone"}),
        ("move_file", {"path": str(outside / "important.ini"), "destination": "desktop"}),
        ("delete_file", {"path": str(outside / "important.ini")}),
    ]:
        r = run_tool(name, args, confirm=YES)
        assert not r.ok, name
    assert (outside / "important.ini").exists() and not (outside / "evil.txt").exists()
    # ...but reading outside is fine
    assert run_tool("read_file", {"path": str(outside / "important.ini")}).ok


def test_move_and_rename(tree):
    r = run_tool("move_file", {"path": "notes.txt", "destination": "desktop"})
    assert r.ok and (tree / "Desktop" / "notes.txt").exists()
    r = run_tool("rename_file", {"path": "~/Desktop/notes.txt", "new_name": "shopping list"})
    assert r.ok and (tree / "Desktop" / "shopping list.txt").exists()  # extension kept
    (tree / "Desktop" / "a.txt").write_text("a")
    assert not run_tool("rename_file", {"path": "~/Desktop/a.txt", "new_name": "shopping list.txt"}).ok
    # rename can't be used to move things elsewhere
    r = run_tool("rename_file", {"path": "~/Desktop/a.txt", "new_name": "../../b.txt"})
    assert r.ok and (tree / "Desktop" / "b.txt").exists()  # stayed in Desktop
    assert not (tree.parent / "b.txt").exists()


def test_delete_always_asks_and_uses_recycle_bin(tree, monkeypatch):
    binned = []
    monkeypatch.setattr(files, "recycler", binned.append)
    target = tree / "Documents" / "notes.txt"
    assert not run_tool("delete_file", {"path": "notes.txt"}).ok  # no way to ask -> no
    assert not run_tool("delete_file", {"path": "notes.txt"}, confirm=NO).ok
    assert binned == [] and target.exists()
    asked = []
    r = run_tool("delete_file", {"path": "notes.txt"}, confirm=lambda t, a, q: asked.append(q) or True)
    assert r.ok and binned == [target] and asked == ["move notes.txt to the Recycle Bin"]


def test_real_recycle_bin_call_is_send2trash(tree, monkeypatch):
    import send2trash
    sent = []
    monkeypatch.setattr(send2trash, "send2trash", sent.append)
    assert run_tool("delete_file", {"path": "notes.txt"}, confirm=YES).ok
    assert sent == [str(tree / "Documents" / "notes.txt")]
