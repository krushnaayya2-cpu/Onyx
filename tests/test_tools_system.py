import pytest

import config
from tools import TOOLS, run_tool, system


class FakeVolume:
    def __init__(self, level=50, exact=True):
        self.level, self.exact, self.muted = level, exact, False

    def get(self):
        return self.level if self.exact else None

    def set(self, pct):
        self.level = pct

    def mute(self, on):
        self.muted = on


@pytest.fixture
def vol(monkeypatch):
    v = FakeVolume()
    monkeypatch.setattr(system, "volume", v)
    return v


@pytest.mark.parametrize("level,expected", [("up", 60), ("down", 40), ("80", 80), ("80%", 80), (25, 25),
                                            ("+5", 55), ("max", 100), ("150", 100), ("-70", 0)])
def test_volume_levels(vol, level, expected):
    r = run_tool("set_volume", {"level": level})
    assert r.ok and vol.level == expected and r.data == expected


def test_mute_unmute(vol):
    assert run_tool("set_volume", {"level": "mute"}).ok and vol.muted
    assert run_tool("set_volume", {"level": "unmute"}).ok and not vol.muted


def test_volume_without_exact_control_uses_media_keys(monkeypatch, win):
    monkeypatch.setattr(system, "volume", FakeVolume(exact=False))
    assert run_tool("set_volume", {"level": "up"}).ok
    assert win.calls == [("press", "volume_up", config.VOLUME_STEP // 2)]


def test_bad_volume(vol):
    assert not run_tool("set_volume", {"level": "banana"}).ok


def test_brightness(monkeypatch):
    class B:
        level = 50
        def get(self): return self.level
        def set(self, p): self.level = p
    b = B()
    monkeypatch.setattr(system, "brightness", b)
    assert run_tool("set_brightness", {"level": "up"}).ok and b.level == 70
    assert run_tool("set_brightness", {"level": "30"}).ok and b.level == 30


def test_brightness_unsupported_display(monkeypatch):
    class B:
        def get(self): raise RuntimeError("no DDC/CI")
    monkeypatch.setattr(system, "brightness", B())
    r = run_tool("set_brightness", {"level": "up"})
    assert not r.ok and "can't be controlled" in r.message


def test_screenshot_saved_in_pictures(home, monkeypatch):
    from PIL import Image
    monkeypatch.setattr(system, "grabber", lambda: Image.new("RGB", (64, 48), "red"))
    r = run_tool("take_screenshot", {})
    assert r.ok
    saved = list((home / "Pictures" / "Screenshots").glob("Onyx_*.png"))
    assert len(saved) == 1 and Image.open(saved[0]).size == (64, 48)


def test_lock_and_sleep(win):
    assert run_tool("lock_screen", {}).ok
    assert not run_tool("sleep_pc", {}).ok  # sleep needs a yes
    assert win.calls == [("lock",)]
    assert run_tool("sleep_pc", {}, confirm=lambda *a: True).ok
    assert win.calls[-1] == ("sleep",)


def test_system_status_reads_real_machine():
    r = run_tool("system_status", {})
    assert r.ok and TOOLS["system_status"].info
    assert "CPU" in r.message and "GB free" in r.message


def test_time():
    r = run_tool("get_time", {})
    assert r.ok and any(d in r.message for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
                                                 "Saturday", "Sunday"))


def test_clipboard(monkeypatch):
    import pyperclip
    box = {"v": ""}
    monkeypatch.setattr(pyperclip, "copy", lambda t: box.update(v=t))
    monkeypatch.setattr(pyperclip, "paste", lambda: box["v"])
    assert run_tool("read_clipboard", {}).message == "the clipboard is empty"
    assert run_tool("copy_to_clipboard", {"text": "नमस्ते Onyx"}).ok
    assert run_tool("read_clipboard", {}).message == "clipboard: नमस्ते Onyx"


NETSH = """
There is 1 interface on the system:

    Name                   : Wi-Fi
    Description            : Intel(R) Wi-Fi 6 AX201 160MHz
    State                  : connected
    SSID                   : HomeNet 5G
    BSSID                  : aa:bb:cc:dd:ee:ff
    Signal                 : 86%
"""


def test_wifi_parse_and_status(monkeypatch):
    assert system.wifi_info(NETSH) == {"state": "connected", "ssid": "HomeNet 5G", "signal": "86%"}
    monkeypatch.setattr(system, "_netsh", lambda *a: NETSH)
    r = run_tool("wifi_status", {})
    assert r.ok and "HomeNet 5G" in r.message


def test_wifi_off_asks_then_on_reconnects(monkeypatch, launched):
    calls = []
    state = {"out": NETSH}

    def netsh(*args):
        calls.append(args)
        if args == ("disconnect",):
            state["out"] = "State : disconnected"
        if args[0] == "connect":
            return "Connection request was completed successfully."
        return state["out"] if args == ("show", "interfaces") else ""
    monkeypatch.setattr(system, "_netsh", netsh)
    assert not run_tool("wifi", {"action": "off"}).ok  # needs a yes
    assert ("disconnect",) not in calls
    assert run_tool("wifi", {"action": "off"}, confirm=lambda *a: True).ok
    assert ("disconnect",) in calls
    r = run_tool("wifi", {"action": "on"})
    assert r.ok and ("connect", "name=HomeNet 5G") in calls


def test_wifi_on_without_known_network_opens_settings(monkeypatch, launched):
    monkeypatch.setattr(system, "_netsh", lambda *a: "State : disconnected")
    assert run_tool("wifi", {"action": "on"}).ok
    assert launched == ["ms-settings:network-wifi"]
