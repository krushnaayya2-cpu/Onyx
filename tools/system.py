"""Volume, brightness, screenshots, lock/sleep, status, time, clipboard, Wi-Fi."""
from __future__ import annotations

import datetime as _dt
import logging
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional, Union

import config
from tools import paths, winapi
from tools.registry import ToolResult, tool

log = logging.getLogger("onyx.tools.system")


def _level_change(level: Union[str, int, float], current: float, step: int) -> Optional[float]:
    """'up' / 'down' / '50' / '50%' / 50 / '+20' -> new percent, or None if not a level."""
    s = str(level).strip().lower().rstrip("%").strip()
    if s in ("up", "increase", "louder", "higher", "more", "brighter"):
        return min(100.0, current + step)
    if s in ("down", "decrease", "quieter", "lower", "less", "dimmer", "softer"):
        return max(0.0, current - step)
    if s in ("max", "maximum", "full"):
        return 100.0
    if s in ("min", "minimum", "zero"):
        return 0.0
    m = re.fullmatch(r"([+-]?)(\d+(?:\.\d+)?)", s)
    if not m:
        return None
    n = float(m.group(2))
    if m.group(1) == "+":
        return min(100.0, current + n)
    if m.group(1) == "-":
        return max(0.0, current - n)
    return max(0.0, min(100.0, n))


# --- volume ---------------------------------------------------------------------

class WindowsVolume:
    """Exact control via pycaw; media-key presses (2% each) if pycaw is missing."""

    def _endpoint(self):
        import comtypes
        try:
            comtypes.CoInitialize()  # tools run on a worker thread
        except OSError:
            pass
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        dev = AudioUtilities.GetSpeakers()
        if hasattr(dev, "EndpointVolume"):  # pycaw >= 2024
            return dev.EndpointVolume
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL
        return cast(dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None), POINTER(IAudioEndpointVolume))

    def get(self) -> Optional[float]:
        try:
            return round(self._endpoint().GetMasterVolumeLevelScalar() * 100)
        except Exception as e:
            log.info("can't read volume (%s)", e)
            return None

    def set(self, pct: float) -> None:
        try:
            ep = self._endpoint()
            ep.SetMute(0, None)
            ep.SetMasterVolumeLevelScalar(pct / 100.0, None)
        except ImportError:
            winapi.press("volume_down", 50)  # fall back to keys: go to 0, then up
            winapi.press("volume_up", int(pct // 2))

    def mute(self, on: bool) -> None:
        try:
            self._endpoint().SetMute(1 if on else 0, None)
        except ImportError:
            winapi.press("volume_mute")


volume = WindowsVolume()


@tool
def set_volume(level: str) -> ToolResult:
    """Change the speaker volume: "up", "down", "mute", "unmute" or a percent like "40"."""
    s = str(level).strip().lower()
    if s in ("mute", "off", "silent"):
        volume.mute(True)
        return ToolResult(True, "muted")
    if s in ("unmute", "on"):
        volume.mute(False)
        return ToolResult(True, "unmuted")
    current = volume.get()
    if current is None:  # no exact control: step with keys
        if s in ("up", "down", "increase", "decrease", "louder", "quieter"):
            winapi.press("volume_up" if s in ("up", "increase", "louder") else "volume_down", config.VOLUME_STEP // 2)
            return ToolResult(True, f"volume {s}")
        current = 50.0
    new = _level_change(s, current, config.VOLUME_STEP)
    if new is None:
        return ToolResult(False, f"'{level}' is not a volume level")
    volume.set(new)
    return ToolResult(True, f"volume {int(new)}%", int(new))


# --- brightness -----------------------------------------------------------------

class Brightness:
    def get(self) -> float:
        import screen_brightness_control as sbc
        return float(sbc.get_brightness(display=0)[0])

    def set(self, pct: float) -> None:
        import screen_brightness_control as sbc
        sbc.set_brightness(int(pct))


brightness = Brightness()


@tool
def set_brightness(level: str) -> ToolResult:
    """Change screen brightness: "up", "down" or a percent like "70"."""
    try:
        current = brightness.get()
    except Exception as e:
        return ToolResult(False, f"brightness can't be controlled on this display ({e})")
    new = _level_change(level, current, config.BRIGHTNESS_STEP)
    if new is None:
        return ToolResult(False, f"'{level}' is not a brightness level")
    brightness.set(new)
    return ToolResult(True, f"brightness {int(new)}%", int(new))


# --- screenshot -----------------------------------------------------------------

def screenshot_dir() -> Path:
    if config.SCREENSHOT_DIR:
        return Path(config.SCREENSHOT_DIR).expanduser()
    return (paths.user_folder("pictures") or paths.home()) / "Screenshots"


def grab():
    from PIL import ImageGrab
    return ImageGrab.grab(all_screens=True)


grabber = grab  # tests swap this


@tool
def take_screenshot() -> ToolResult:
    """Take a screenshot of the whole screen and save it in Pictures\\Screenshots."""
    img = grabber()
    folder = screenshot_dir()
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"Onyx_{_dt.datetime.now():%Y-%m-%d_%H-%M-%S}.png"
    img.save(p)
    return ToolResult(True, f"screenshot saved as {p.name} in {folder.name}", str(p))


# --- power ----------------------------------------------------------------------

@tool
def lock_screen() -> ToolResult:
    """Lock the PC (like Windows+L)."""
    winapi.lock()
    return ToolResult(True, "locked")


@tool(confirm="put the PC to sleep")
def sleep_pc() -> ToolResult:
    """Put the PC to sleep (asks the user first)."""
    winapi.sleep()
    return ToolResult(True, "going to sleep")


# --- status ---------------------------------------------------------------------

@tool(info=True)
def system_status() -> ToolResult:
    """Battery, CPU, memory and disk space."""
    import psutil
    parts, data = [], {}
    bat = psutil.sensors_battery()
    if bat is not None:
        data["battery"] = round(bat.percent)
        data["charging"] = bool(bat.power_plugged)
        s = f"battery {round(bat.percent)}% ({'charging' if bat.power_plugged else 'on battery'}"
        if not bat.power_plugged and bat.secsleft not in (psutil.POWER_TIME_UNKNOWN, psutil.POWER_TIME_UNLIMITED):
            s += f", about {bat.secsleft // 3600}h {bat.secsleft % 3600 // 60}m left"
        parts.append(s + ")")
    else:
        parts.append("no battery (desktop PC)")
    data["cpu"] = psutil.cpu_percent(interval=0.3)
    data["memory"] = psutil.virtual_memory().percent
    du = shutil.disk_usage(paths.home())
    data["disk_free_gb"] = round(du.free / 1e9)
    parts += [f"CPU {data['cpu']:.0f}%", f"memory {data['memory']:.0f}% used", f"{data['disk_free_gb']} GB free on disk"]
    return ToolResult(True, ", ".join(parts), data)


@tool(info=True)
def get_time() -> ToolResult:
    """The current date and time."""
    now = _dt.datetime.now()
    return ToolResult(True, now.strftime("%A %d %B %Y, %I:%M %p").replace(" 0", " "), now.isoformat())


# --- clipboard ------------------------------------------------------------------

@tool(info=True)
def read_clipboard() -> ToolResult:
    """Read the text currently copied to the clipboard."""
    import pyperclip
    text = pyperclip.paste() or ""
    if not text.strip():
        return ToolResult(True, "the clipboard is empty", "")
    return ToolResult(True, "clipboard: " + text[: config.READ_MAX_CHARS], text)


@tool
def copy_to_clipboard(text: str) -> ToolResult:
    """Put text on the clipboard so the user can paste it."""
    import pyperclip
    pyperclip.copy(str(text))
    return ToolResult(True, "copied to the clipboard")


# --- Wi-Fi ----------------------------------------------------------------------

def _netsh(*args: str) -> str:
    """Fixed netsh wlan commands only (never user text as a command)."""
    if sys.platform != "win32":
        raise winapi.NotOnWindows()
    r = subprocess.run(["netsh", "wlan", *args], capture_output=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")


def wifi_info(text: str) -> dict:
    """Parse `netsh wlan show interfaces`."""
    info = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        k, _, v = line.partition(":")
        k, v = k.strip().lower(), v.strip()
        if k == "ssid":
            info["ssid"] = v
        elif k == "state":
            info["state"] = v.lower()
        elif k == "signal":
            info["signal"] = v
    return info


def _last_ssid_file() -> Path:
    return config.DATA_DIR / "wifi_last.txt"


@tool(info=True)
def wifi_status() -> ToolResult:
    """Is Wi-Fi connected, to which network, and how strong."""
    info = wifi_info(_netsh("show", "interfaces"))
    if info.get("ssid"):
        return ToolResult(True, f"connected to {info['ssid']} (signal {info.get('signal', '?')})", info)
    return ToolResult(True, "Wi-Fi is not connected", info)


@tool(confirm="turn Wi-Fi off (disconnect)", needs_confirm=lambda a: str(a.get("action", "")).lower() == "off")
def wifi(action: str) -> ToolResult:
    """Turn Wi-Fi "off" (disconnect, asks first) or "on" (reconnect to the last network)."""
    a = str(action).strip().lower()
    info = wifi_info(_netsh("show", "interfaces"))
    if a == "off":
        if info.get("ssid"):
            config.DATA_DIR.mkdir(parents=True, exist_ok=True)
            _last_ssid_file().write_text(info["ssid"], encoding="utf-8")
        _netsh("disconnect")
        return ToolResult(True, "Wi-Fi disconnected")
    if a == "on":
        if info.get("ssid"):
            return ToolResult(True, f"already connected to {info['ssid']}")
        f = _last_ssid_file()
        if f.exists():
            ssid = f.read_text(encoding="utf-8").strip()
            out = _netsh("connect", f"name={ssid}")
            if "success" in out.lower():
                return ToolResult(True, f"connecting to {ssid}")
        import tools.apps
        tools.apps.launcher("ms-settings:network-wifi")
        return ToolResult(True, "opened Wi-Fi settings so you can pick a network")
    return ToolResult(False, f"unknown Wi-Fi action '{action}' (use on or off)")
