"""Which command is being handled right now (for the audit log)."""
from __future__ import annotations

import threading

_local = threading.local()


def set_command(text: str, source: str) -> None:
    _local.command, _local.source = text, source


def command() -> tuple[str, str]:
    return getattr(_local, "command", ""), getattr(_local, "source", "")
