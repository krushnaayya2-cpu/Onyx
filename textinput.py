"""Typed commands in the terminal. Always on (if there is a terminal);
the only input when the microphone is unavailable."""
from __future__ import annotations

import logging
import sys
import threading

log = logging.getLogger("onyx.text")

HELP = "Type a command (e.g. 'open notepad', 'नोटपैड खोलो'). 'pause', 'resume', 'quit'."


def start(assistant, state) -> bool:
    if sys.stdin is None or not sys.stdin.isatty():
        return False  # started with pythonw / no console

    def loop():
        while state.running:
            try:
                line = input()
            except (EOFError, KeyboardInterrupt):
                break
            except UnicodeDecodeError:
                print("(couldn't read that text; try again)")
                continue
            cmd = line.strip()
            low = cmd.lower()
            if not cmd:
                continue
            if low in ("quit", "exit", "bye onyx"):
                state.quit()
                break
            if low == "pause":
                state.paused = True
                print("(paused: voice ignored, typed commands still work)")
                continue
            if low == "resume":
                state.paused = False
                print("(listening again)")
                continue
            assistant.submit(cmd, source="text")

    threading.Thread(target=loop, name="text-input", daemon=True).start()
    return True
