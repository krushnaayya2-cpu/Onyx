import config
from tools import apps, run_tool


def test_open_allowlisted(launched):
    assert run_tool("open_app", {"name": "calculator"}).ok
    assert launched == ["calc.exe"]


def test_start_menu_discovery(tmp_path, monkeypatch, launched):
    sm = tmp_path / "Programs"
    (sm / "VideoLAN").mkdir(parents=True)
    for p in ["Spotify.lnk", "VideoLAN/VLC media player.lnk", "VideoLAN/Uninstall VLC.lnk",
              "Microsoft Word.lnk", "Visual Studio Code.lnk", "readme.txt"]:
        (sm / p).write_text("x")
    found = {a.key for a in apps.start_menu_apps([sm])}
    assert found == {"Spotify", "VLC media player", "Microsoft Word", "Visual Studio Code"}  # no uninstaller

    monkeypatch.setattr(config, "ALLOW_START_MENU_APPS", True)
    monkeypatch.setattr(apps, "start_menu_dirs", lambda: [sm])
    monkeypatch.setattr(apps, "_cache", (0.0, []))
    for spoken, shortcut in [("spotify", "Spotify.lnk"), ("vlc", "VLC media player.lnk"),
                             ("word", "Microsoft Word.lnk"), ("visual studio code", "Visual Studio Code.lnk")]:
        r = run_tool("open_app", {"name": spoken})
        assert r.ok, spoken
        assert launched[-1].endswith(shortcut)
    assert not run_tool("open_app", {"name": "uninstall vlc"}).ok


def test_start_menu_apps_can_be_disabled(tmp_path, monkeypatch, launched):
    sm = tmp_path / "P"
    sm.mkdir()
    (sm / "Spotify.lnk").write_text("x")
    monkeypatch.setattr(apps, "start_menu_dirs", lambda: [sm])
    monkeypatch.setattr(apps, "_cache", (0.0, []))
    monkeypatch.setattr(config, "ALLOW_START_MENU_APPS", False)
    assert not run_tool("open_app", {"name": "spotify"}).ok


def test_close_app_by_exe_and_by_title(win, launched):
    win.add(1, "Untitled - Notepad", "notepad.exe")
    win.add(2, "notes.txt - Notepad", "notepad.exe")
    win.add(3, "Calculator", "applicationframehost.exe")  # UWP apps live in a host process
    win.add(4, "Inbox - Google Chrome", "chrome.exe")
    r = run_tool("close_app", {"name": "notepad"})
    assert r.ok and win.calls == [("close", 1), ("close", 2)]
    win.calls.clear()
    assert run_tool("close_app", {"name": "कैलकुलेटर"}).ok
    assert win.calls == [("close", 3)]


def test_close_app_not_open(win, launched):
    r = run_tool("close_app", {"name": "paint"})
    assert not r.ok and "not open" in r.message and win.calls == []


def test_switch_to_open_app_focuses_it(win, launched):
    win.add(7, "Inbox - Google Chrome", "chrome.exe")
    assert run_tool("switch_to_app", {"name": "chrome"}).ok
    assert win.calls == [("focus", 7)] and launched == []


def test_switch_to_closed_app_opens_it(win, launched):
    r = run_tool("switch_to_app", {"name": "notepad"})
    assert r.ok and launched == ["notepad.exe"]


def test_list_open_apps_is_info(win):
    win.add(1, "Untitled - Notepad", "notepad.exe")
    r = run_tool("list_open_apps", {})
    assert r.ok and "Notepad" in r.message
