"""Turning a short spoken command into a good prompt for the chosen model."""
from __future__ import annotations

import datetime as dt

LANG_NAMES = {"en": "English", "hi": "Hindi (Devanagari script)", "mr": "Marathi (Devanagari script)"}

ROLE = {
    "code": "You are an expert software engineer. Give complete, working, well-commented code, then a short "
            "explanation of how to run it. Prefer Python unless another language is asked for. Mention any "
            "assumption you had to make.",
    "reasoning": "You are a careful analyst. Think the problem through, then give a clear recommendation or "
                 "answer first, followed by the key reasons, trade-offs and any numbers that matter.",
    "writing": "You are a skilled writer. Produce the requested text ready to use, in the tone that fits "
               "(formal for official letters and applications, warm for personal messages).",
    "long": "You are summarising documents for a busy person. Start with a short overview, then the key points, "
            "decisions, dates and numbers, then anything that needs their action.",
    "vision": "You are looking at an image or screenshot for the user. Describe what matters for their "
              "question; if it's an error or a form, explain what it means and what to do.",
    "simple": "You are a helpful assistant. Answer accurately and briefly.",
    "private": "You are a helpful assistant running privately on the user's own PC. Answer accurately.",
}


def system(kind: str, lang: str, now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now()
    language = LANG_NAMES.get(lang, "English")
    return (
        f"{ROLE.get(kind, ROLE['simple'])}\n\n"
        f"The user asked by voice through Onyx, their personal assistant on a Windows PC in India. "
        f"Today is {now:%A %d %B %Y}.\n"
        "Write the full answer first (it will be saved as a document for them to read).\n"
        f"Then end with ONE final line that starts with 'SPOKEN:' and gives a one or two sentence summary to be "
        f"read aloud in {language}: plain spoken words, no lists, no URLs, no code, no markdown."
    )


def user(command: str, context: str = "") -> str:
    """The user's words, made explicit, with any helpful context."""
    task = command.strip()
    parts = [f"Task: {task}"]
    if context:
        parts.append(f"Context:\n{context}")
    return "\n\n".join(parts)


def split_spoken(text: str) -> tuple[str, str]:
    """(full answer without the SPOKEN line, spoken summary or '')."""
    lines = text.rstrip().splitlines()
    for i in range(len(lines) - 1, max(-1, len(lines) - 6), -1):
        line = lines[i].strip().lstrip("*_# ").strip()
        if line.upper().startswith("SPOKEN:"):
            spoken = line.split(":", 1)[1].strip().strip("*_ ").strip()
            body = "\n".join(lines[:i] + lines[i + 1:]).strip()
            return body, spoken
    return text.strip(), ""
