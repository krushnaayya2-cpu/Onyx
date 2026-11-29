from tools import run_tool
from tools.windows import snap_rect


def test_minimize_maximize_front_window(win):
    win.add(5, "Untitled - Notepad", "notepad.exe")
    assert run_tool("window_action", {"action": "minimize"}).ok
    assert run_tool("window_action", {"action": "maximise"}).ok  # British spelling too
    assert win.calls == [("show", 5, 6), ("show", 5, 3)]


def test_snap_named_app_left_and_right(win):
    win.add(5, "Untitled - Notepad", "notepad.exe")
    win.add(9, "Inbox - Google Chrome", "chrome.exe")
    assert run_tool("window_action", {"action": "snap_left", "app": "chrome"}).ok
    assert ("move", 9, 0, 0, 960, 1040) in win.calls
    assert run_tool("window_action", {"action": "right", "app": "notepad"}).ok
    assert ("move", 5, 960, 0, 1920, 1040) in win.calls
    assert snap_rect((0, 0, 1920, 1040), "snap_top") == (0, 0, 1920, 520)


def test_show_desktop_and_errors(win):
    assert run_tool("window_action", {"action": "minimize_all"}).ok
    assert win.calls == [("combo", "win", "d")]
    assert not run_tool("window_action", {"action": "explode"}).ok
    assert not run_tool("window_action", {"action": "close", "app": "paint"}).ok


def test_media_keys(win):
    for action, key in [("pause", "play_pause"), ("play", "play_pause"), ("next", "next"),
                        ("previous", "previous"), ("stop", "stop")]:
        assert run_tool("media_control", {"action": action}).ok
        assert win.calls[-1] == ("press", key)
    assert not run_tool("media_control", {"action": "rewind time"}).ok


def test_youtube_search_opens_results(launched):
    assert run_tool("youtube_search", {"query": "arijit singh songs"}).ok
    assert launched == ["https://www.youtube.com/results?search_query=arijit+singh+songs"]
    run_tool("youtube_search", {"query": "लावणी"})
    assert launched[-1].endswith("%E0%A4%B2%E0%A4%BE%E0%A4%B5%E0%A4%A3%E0%A5%80")
