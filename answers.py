"""Understanding a spoken yes/no. Anything unclear counts as NO."""
from __future__ import annotations

import re
import unicodedata

_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "haan", "han", "haa", "ha", "hoy", "ho", "ji",
        "हाँ", "हां", "हा", "हो", "होय", "जी", "ठीक", "बिलकुल", "बिल्कुल", "चलेगा", "चालेल", "proceed", "confirm",
        "confirmed", "correct", "absolutely", "theek", "thik", "bilkul", "kar", "karo", "do"}
_NO = {"no", "not", "don", "nope", "nah", "nahi", "nahin", "nai", "na", "nako", "mat", "cancel", "stop", "dont", "don't",
       "नहीं", "नही", "ना", "नको", "मत", "रहने", "राहू", "wait", "ruko", "रुको", "थांब", "never"}
_YES_PHRASES = ("go ahead", "do it", "kar do", "कर दो", "कर दे", "करा", "हो कर")


def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text.lower())
    return [w for w in re.split(r"[\s,.!?;:।\"']+", text) if w]


def is_yes(text: str | None) -> bool:
    """True only for a clear yes. 'no', mixed answers, silence and mumbles are no."""
    if not text:
        return False
    words = _words(text)
    if not words or any(w in _NO for w in words):
        return False
    if len(words) > 6:
        return False  # a long answer is not a clear yes
    low = " ".join(words)
    return any(w in _YES for w in words) or any(p in low for p in _YES_PHRASES)
