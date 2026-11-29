"""AI manager: one way to ask local or cloud models, with routing, fallback,
privacy and a monthly budget.

    from ai_manager import ask
    text = ask("Explain recursion", model="auto")         # router picks
    text = ask("Summarise this", model="claude", files=["report.pdf"])
"""
from __future__ import annotations

from typing import Optional


def ask(prompt: str, model: str = "auto", files: Optional[list] = None) -> str:
    """The common interface: prompt (+ files) -> answer text."""
    from ai_manager.router import run
    return run(prompt, model=model, files=files).text
