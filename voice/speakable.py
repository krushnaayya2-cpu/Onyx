"""Making text fit to be heard: no URLs, code, markdown or long lists.

The full text is still printed on screen; only what is *said* is shortened.
"""
from __future__ import annotations

import re
import unicodedata

import config

CODE = {"en": "The code is on screen.", "hi": "कोड स्क्रीन पर है।", "mr": "कोड स्क्रीनवर आहे."}
MORE = {"en": "and {n} more", "hi": "और {n} और", "mr": "आणि आणखी {n}"}
REST = {"en": "I've put the rest on screen.", "hi": "बाकी स्क्रीन पर है।", "mr": "बाकी स्क्रीनवर आहे."}

_LIST = re.compile(r"^\s*(?:[-*•▪◦]|\d{1,2}[.)])\s+(.*)$")
_SENT = re.compile(r"(?<=[.!?।॥])\s+")


def _l(table: dict, lang: str) -> str:
    return table.get(lang) or table["en"]


def _no_symbols(t: str) -> str:
    """Drop emoji and pictographs (category So), keep letters, digits, punctuation, Devanagari."""
    return "".join(ch for ch in t if unicodedata.category(ch) != "So")


def make_speakable(text: str, lang: str = "en") -> str:
    if not text:
        return ""
    t = text
    # Code blocks: never read code aloud.
    had_code = bool(re.search(r"```", t))
    t = re.sub(r"```.*?(```|$)", " ", t, flags=re.S)
    t = re.sub(r"`([^`]{1,24})`", r"\1", t)  # short inline code: say the word
    t = re.sub(r"`[^`]*`", " ", t)
    # URLs (and bare www. links) are never read out.
    t = re.sub(r"\(?\s*(?:https?://|www\.)\S+\s*\)?", " ", t)
    # Lists: keep the first three items.
    lines, items, out = t.splitlines(), [], []

    def flush():
        if items:
            shown = ", ".join(i.rstrip(".;,") for i in items[:3])
            if len(items) > 3:
                shown += ", " + _l(MORE, lang).format(n=len(items) - 3)
            out.append(shown + ("." if lang != "hi" else "।"))
            items.clear()
    for line in lines:
        m = _LIST.match(line)
        if m:
            items.append(m.group(1).strip())
        else:
            flush()
            out.append(line)
    flush()
    t = " ".join(out)
    # Markdown, tables, long asides, emoji.
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"[*_#>|~]+", " ", t)
    t = re.sub(r"\([^)]{60,}\)", " ", t)
    t = _no_symbols(t)
    t = re.sub(r"\s+([,.!?।])", r"\1", t)
    t = " ".join(t.split()).strip(" ,;:")
    if had_code:
        t = (t + " " + _l(CODE, lang)).strip()
    # Long replies: the first few sentences, then "the rest is on screen".
    limit = config.SPEAK_MAX_CHARS
    if len(t) > limit:
        kept = ""
        for s in _SENT.split(t):
            if kept and len(kept) + len(s) > limit:
                break
            kept = (kept + " " + s).strip()
        t = (kept[:limit] + " " + _l(REST, lang)).strip()
    return t
