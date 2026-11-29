import sqlite3

import config
import tools


def test_tools_are_registered_and_described():
    assert {"open_app", "remember"} <= set(tools.TOOLS)
    desc = tools.describe_tools()
    assert "open_app(name)" in desc and "remember(text)" in desc
    assert "find_files(name, folder?) (info)" in desc  # optional args and info tools are marked


def test_open_app_launches_allowlisted_target(launched):
    r = tools.run_tool("open_app", {"name": "Notepad"})
    assert r.ok and launched == ["notepad.exe"]


def test_open_app_hindi_marathi_names(launched):
    assert tools.run_tool("open_app", {"name": "नोटपैड"}).ok
    assert tools.run_tool("open_app", {"name": "नोटपॅड"}).ok
    assert tools.run_tool("open_app", {"name": "क्रोम"}).ok
    assert launched == ["notepad.exe", "notepad.exe", "chrome.exe"]


def test_open_app_refuses_unknown_and_never_runs_it(launched):
    for name in ["cmd.exe /c del *", "powershell", "regedit", "", "../../evil.exe"]:
        r = tools.run_tool("open_app", {"name": name})
        assert not r.ok
    assert launched == []


def test_launch_failure_is_reported_not_raised(monkeypatch, launched):
    def boom(target):
        raise FileNotFoundError(target)
    import tools.apps
    monkeypatch.setattr(tools.apps, "launcher", boom)
    r = tools.run_tool("open_app", {"name": "chrome"})
    assert not r.ok and "could not start" in r.message


def test_unknown_tool_and_bad_args():
    assert not tools.run_tool("format_disk", {}).ok
    assert not tools.run_tool("open_app", {}).ok  # missing arg
    assert tools.run_tool(None, {}) is None
    # invented extra args are ignored, not passed through
    assert tools.run_tool("remember", {"text": "x", "evil": 1}).ok


def test_remember_saves_to_sqlite():
    assert tools.run_tool("remember", {"text": "My meeting is at 10"}).ok
    assert not tools.run_tool("remember", {"text": "   "}).ok
    rows = sqlite3.connect(config.DB_PATH).execute("SELECT text FROM notes").fetchall()
    assert rows == [("My meeting is at 10",)]
    from tools.notes import recent_notes
    assert recent_notes() == ["My meeting is at 10"]
