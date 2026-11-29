"""The system tray icon: Pause/Resume, Stop everything, Settings, Logs,
Start with Windows, Quit. Runs on its own thread (pystray)."""
from __future__ import annotations

import logging
import os
import sys
import threading
from typing import Callable

import config
from desktop import autostart

log = logging.getLogger("onyx.tray")


def icon_image(paused: bool = False, size: int = 64):
    """A glowing circle like the orb (grey when paused)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    color = (120, 128, 136) if paused else config.ORB_COLOR
    for i in range(6, 0, -1):
        a = int(255 * (1 - i / 7) * 0.6)
        r = size * (0.30 + 0.03 * i)
        d.ellipse([size / 2 - r, size / 2 - r, size / 2 + r, size / 2 + r], fill=color + (a,))
    r = size * 0.3
    d.ellipse([size / 2 - r, size / 2 - r, size / 2 + r, size / 2 + r], fill=color + (255,))
    return img


def open_folder(path) -> None:
    os.makedirs(path, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(path))


class TrayActions:
    """What the menu does (kept apart from pystray so it can be tested)."""

    def __init__(self, state, on_stop: Callable[[], None], on_settings: Callable[[], None],
                 on_quit: Callable[[], None]):
        self.state, self.on_stop, self.on_settings, self.on_quit = state, on_stop, on_settings, on_quit
        self.changed: Callable[[], None] = lambda: None

    def toggle_pause(self, *_):
        self.state.paused = not self.state.paused
        log.info("paused" if self.state.paused else "resumed")
        self.changed()

    def stop(self, *_):
        self.on_stop()

    def settings(self, *_):
        self.on_settings()

    def logs(self, *_):
        open_folder(config.LOG_DIR)

    def toggle_autostart(self, *_):
        if autostart.is_enabled():
            autostart.disable()
        else:
            autostart.enable()
        self.changed()

    def quit(self, *_):
        self.on_quit()

    def items(self) -> list[tuple[str, Callable, Callable[[], bool] | None]]:
        """(label, action, checked?) for each menu entry."""
        return [
            ("Pause listening", self.toggle_pause, lambda: self.state.paused),
            (f"Stop everything ({config.KILL_HOTKEY.title()})", self.stop, None),
            ("Settings…", self.settings, None),
            ("Open logs", self.logs, None),
            ("Start with Windows", self.toggle_autostart, autostart.is_enabled),
            ("Quit Onyx", self.quit, None),
        ]


class Tray:
    def __init__(self, actions: TrayActions):
        self.actions = actions
        self.icon = None

    def start(self) -> bool:
        if not config.TRAY:
            return False
        try:
            import pystray
        except Exception as e:  # not installed, or no desktop to show it on
            log.info("no tray icon: %s", e)
            return False
        entries = []
        for label, fn, checked in self.actions.items():
            if checked is not None:
                entries.append(pystray.MenuItem(label, fn, checked=lambda item, c=checked: c()))
            else:
                entries.append(pystray.MenuItem(label, fn, default=(label == "Settings…")))
        self.icon = pystray.Icon("Onyx", icon_image(), "Onyx", menu=pystray.Menu(*entries))
        self.actions.changed = self.refresh
        threading.Thread(target=self.icon.run, name="tray", daemon=True).start()
        return True

    def refresh(self) -> None:
        if self.icon is not None:
            self.icon.icon = icon_image(self.actions.state.paused)
            self.icon.title = "Onyx (paused)" if self.actions.state.paused else "Onyx"
            try:
                self.icon.update_menu()
            except Exception:
                pass

    def stop(self) -> None:
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass
