"""Real Win32 calls on a real Windows desktop (runs in CI on windows-latest).

Skipped elsewhere. Never locks, sleeps, or touches Wi-Fi settings.
"""
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


def wait(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.2)
    return None


@pytest.fixture
def notepad():
    from tools import apps
    proc = subprocess.Popen(["notepad.exe"])
    w = wait(lambda: (apps.windows_of("notepad") or [None])[0], 15)
    assert w is not None, "Notepad window never appeared"
    yield w
    from tools import winapi
    if winapi.exists(w.hwnd):
        winapi.close(w.hwnd)
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_list_windows_sees_notepad(notepad):
    from tools import winapi
    assert notepad.exe == "notepad.exe" and "Notepad" in notepad.title
    assert any(w.hwnd == notepad.hwnd for w in winapi.list_windows())


def test_minimize_maximize_restore(notepad):
    from tools import run_tool, winapi
    assert run_tool("window_action", {"action": "minimize", "app": "notepad"}).ok
    assert wait(lambda: winapi.is_minimized(notepad.hwnd), 5)
    assert run_tool("window_action", {"action": "maximize", "app": "notepad"}).ok
    assert wait(lambda: winapi.is_maximized(notepad.hwnd), 5)
    assert run_tool("window_action", {"action": "restore", "app": "notepad"}).ok
    assert wait(lambda: not winapi.is_maximized(notepad.hwnd) and not winapi.is_minimized(notepad.hwnd), 5)


def test_snap_left_and_right(notepad):
    from tools import run_tool, winapi
    work = winapi.work_area(notepad.hwnd)
    mid = (work[0] + work[2]) // 2
    assert run_tool("window_action", {"action": "snap_left", "app": "notepad"}).ok
    time.sleep(0.5)
    l, t, r, b = winapi.rect(notepad.hwnd)
    # outer rect includes invisible borders (a few px)
    assert abs(l - work[0]) <= 12 and abs(r - mid) <= 12 and abs(t - work[1]) <= 12, (l, t, r, b, work)
    assert run_tool("window_action", {"action": "snap_right", "app": "notepad"}).ok
    time.sleep(0.5)
    l, t, r, b = winapi.rect(notepad.hwnd)
    assert abs(l - mid) <= 12 and abs(r - work[2]) <= 12, (l, t, r, b, work)


def test_switch_focuses(notepad):
    from tools import run_tool, winapi
    assert run_tool("switch_to_app", {"name": "notepad"}).ok
    assert wait(lambda: winapi.foreground() == notepad.hwnd, 5)


def test_close_app(notepad):
    from tools import run_tool, winapi
    assert run_tool("close_app", {"name": "notepad"}).ok
    assert wait(lambda: not winapi.exists(notepad.hwnd), 10)


def test_open_app_with_real_launcher():
    from tools import apps, run_tool, winapi
    before = {w.hwnd for w in apps.windows_of("notepad")}
    assert run_tool("open_app", {"name": "notepad"}).ok
    new = wait(lambda: [w for w in apps.windows_of("notepad") if w.hwnd not in before], 15)
    assert new
    for w in new:
        winapi.close(w.hwnd)


def test_clipboard_unicode():
    from tools import run_tool
    assert run_tool("copy_to_clipboard", {"text": "नमस्ते Onyx ✓"}).ok
    assert run_tool("read_clipboard", {}).message == "clipboard: नमस्ते Onyx ✓"


def test_real_screenshot(tmp_path, monkeypatch):
    import config
    from tools import run_tool
    monkeypatch.setattr(config, "SCREENSHOT_DIR", str(tmp_path))
    r = run_tool("take_screenshot", {})
    assert r.ok
    from PIL import Image
    img = Image.open(r.data)
    assert img.size[0] >= 640 and img.size[1] >= 480


def test_known_folders_and_start_menu():
    from tools import apps, paths, winapi
    docs = winapi.known_folder("documents")
    assert docs is not None and docs.exists()
    assert paths.user_folder("downloads") is not None
    assert len(apps.start_menu_apps()) > 0


def test_system_status_volume_media_wifi_do_not_crash():
    from tools import run_tool
    assert run_tool("system_status", {}).ok
    assert run_tool("get_time", {}).ok
    r = run_tool("set_volume", {"level": "up"})  # CI may have no audio device; must not crash
    assert r is not None
    assert run_tool("media_control", {"action": "pause"}).ok
    assert run_tool("wifi_status", {}).ok  # servers have no Wi-Fi: "not connected"


def test_recycle_bin_delete(tmp_path):
    from tools import files
    p = tmp_path / "onyx-delete-me.txt"
    p.write_text("x")
    files._recycle(p)
    assert not p.exists()


def _press_combo(*vks):
    import ctypes
    u = ctypes.WinDLL("user32")
    for vk in vks:
        u.keybd_event(vk, 0, 0, 0)
    for vk in reversed(vks):
        u.keybd_event(vk, 0, 2, 0)


def test_kill_switch_hotkey_ctrl_alt_esc():
    import threading

    from safety.hotkey import Hotkey
    fired = threading.Event()
    hk = Hotkey("ctrl+alt+esc", fired.set)
    assert hk.start(), hk.failed
    try:
        _press_combo(0x11, 0x12, 0x1B)  # Ctrl, Alt, Esc
        assert fired.wait(3), "pressing Ctrl+Alt+Esc did not trigger the kill switch"
    finally:
        hk.stop()


def test_hotkey_already_taken_is_reported():
    from safety.hotkey import Hotkey
    a = Hotkey("ctrl+alt+f11", lambda: None)
    b = Hotkey("ctrl+alt+f11", lambda: None)
    assert a.start()
    try:
        assert not b.start() and "already used" in b.failed
    finally:
        a.stop()


def test_windows_builtin_voice_works_offline():
    """The last-resort offline voice: SAPI, built into every Windows."""
    from voice.offline_tts import SapiSynth
    pcm, sr = SapiSynth().synthesize("Hello, this is Onyx speaking offline.", "en")
    assert sr == 22050 and len(pcm) / sr > 0.5 and abs(pcm).max() > 100


def test_start_with_windows_registry(monkeypatch):
    from desktop import autostart
    monkeypatch.setattr(autostart, "NAME", "OnyxTest")  # don't touch a real Onyx entry
    autostart.disable()
    assert not autostart.is_enabled()
    autostart.enable()
    try:
        assert autostart.is_enabled()
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, autostart.RUN_KEY) as k:
            value, _ = winreg.QueryValueEx(k, "OnyxTest")
        assert value.endswith('main.py" --background')
    finally:
        autostart.disable()
    assert not autostart.is_enabled()


def test_settings_window_opens_and_saves():
    import tkinter as tk

    import settings
    from desktop import settings_window
    root = tk.Tk()
    root.withdraw()
    try:
        win = settings_window.open_window(root)
        root.update()
        win.save()
        root.update()
        assert settings.get("voice") == "female"  # saved without changes
    finally:
        root.destroy()


def test_tray_icon_starts_and_stops():
    from desktop.tray import Tray, TrayActions
    from state import State
    t = Tray(TrayActions(State(), lambda: None, lambda: None, lambda: None))
    assert t.start()
    time.sleep(1.0)
    t.refresh()
    t.stop()
