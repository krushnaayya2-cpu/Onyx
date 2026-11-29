"""State shared between the assistant thread and the orb (main thread).

Plain attribute reads/writes of small values are atomic in CPython, so the
orb can read these every frame without locks.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

MODES = ("idle", "listening", "thinking", "speaking", "working")  # working = acting in the browser


@dataclass
class State:
    mode: str = "idle"
    level: float = 0.0  # 0..1 loudness of mic (listening) or voice (speaking)
    running: bool = True
    paused: bool = False
    speaking: bool = False  # True while audio is playing; the mic ignores input
    mic_muted_until: float = 0.0  # monotonic time; echo tail after speaking
    status: str = ""  # short text shown in the console / tooltip
    stop_event: threading.Event = field(default_factory=threading.Event)

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(mode)
        self.mode = mode
        if mode in ("idle", "thinking"):
            self.level = 0.0

    def mic_open(self) -> bool:
        """False while Onyx is talking (or just finished), to avoid echo loops."""
        return not self.speaking and time.monotonic() >= self.mic_muted_until

    def quit(self) -> None:
        self.running = False
        self.stop_event.set()


state = State()
