"""The kill switch: "Onyx stop", typed "stop", the orb's Stop item or
Ctrl+Alt+Esc halt everything at once.

trigger() stops speech, drops queued commands, answers any open question
with "no", and makes every tool call refuse to start until the next command.
"""
from __future__ import annotations

import logging
import re
import threading
import unicodedata
from typing import Callable

import config

log = logging.getLogger("onyx.safety")


class Stopped(Exception):
    """Raised inside long work when the kill switch is pulled."""


class KillSwitch:
    def __init__(self):
        self._event = threading.Event()
        self._listeners: list[Callable[[], None]] = []
        self.count = 0

    @property
    def halted(self) -> bool:
        return self._event.is_set()

    def on_trigger(self, fn: Callable[[], None]) -> None:
        self._listeners.append(fn)

    def trigger(self, source: str) -> None:
        from safety import audit_log
        self.count += 1
        self._event.set()
        log.warning("KILL SWITCH (%s): stopping everything", source)
        audit_log.write("kill_switch", source=source)
        for fn in list(self._listeners):
            try:
                fn()
            except Exception:
                log.exception("kill-switch listener failed")

    def reset(self) -> None:
        self._event.clear()

    def check(self) -> None:
        if self._event.is_set():
            raise Stopped()


kill = KillSwitch()

_FILLER = {"please", "plz", "ok", "okay", "now", "just", "right", "jaldi", "ab", "अब", "प्लीज़", "प्लीज",
           "onyx", "ओनिक्स", "hey", "arre", "अरे", "it", "everything", "all", "सब", "सगळं", "कृपया"}


def _norm(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text.lower())
    return [w for w in re.split(r"[\s,.!?;:।\"']+", text) if w]


_STOP = {tuple(_norm(w)) for w in config.STOP_WORDS}


def is_stop(text: str) -> bool:
    """'stop', 'Onyx stop', 'please stop', 'रुको', 'थांबा', 'बस करो'... but not 'stop the music'."""
    words = [w for w in _norm(text or "") if w not in _FILLER]
    if not words:
        return False
    if tuple(words) in _STOP:
        return True
    # "बस करो" / "bas karo" / "stop now please"
    return len(words) == 2 and (words[0],) in _STOP and words[1] in ("karo", "kar", "करो", "कर", "करा", "kara")
