"""Which command is being handled right now (for the audit log)."""
from __future__ import annotations

import threading

_local = threading.local()


def set_command(text: str, source: str, lang: str = "en") -> None:
    _local.command, _local.source, _local.lang = text, source, lang


def set_lang(lang: str) -> None:
    _local.lang = lang


def command() -> tuple[str, str]:
    return getattr(_local, "command", ""), getattr(_local, "source", "")


def lang() -> str:
    """Language of the command being handled (tools use it to answer in kind)."""
    return getattr(_local, "lang", "en")
