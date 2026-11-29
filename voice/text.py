"""Text helpers shared by the wake word and intent matching.

normalize() turns Latin or Devanagari text into rough lowercase Latin so
"Onyx", "ओनिक्स" and "onix" can be compared with plain fuzzy matching.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

# Rough Devanagari -> Latin. Inherent vowels are dropped on purpose: it makes
# spelling variants (ओनिक्स / ओनिकस) collapse to the same string.
_DEVA = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ए": "e", "ऐ": "ai",
    "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e", "ऋ": "ri",
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "े": "e", "ै": "ai", "ो": "o",
    "ौ": "au", "ॉ": "o", "ॅ": "e", "ृ": "ri", "ं": "n", "ँ": "n", "ः": "h",
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh",
    "ज": "j", "झ": "jh", "ञ": "n", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh",
    "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p",
    "फ": "f", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l",
    "ळ": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h", "क़": "k",
    "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "d", "ढ़": "dh", "फ़": "f",
    "्": "", "़": "", "‍": "", "‌": "", "।": " ", "॥": " ",
}
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text.lower())
    out = []
    for ch in text:
        out.append(_DEVA.get(ch, ch))
    text = "".join(out)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = _PUNCT.sub(" ", text)
    return " ".join(text.split())


def similar(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def tokens(text: str) -> list[str]:
    """Split original text into words, dropping punctuation-only pieces."""
    return [t for t in re.split(r"[\s,.!?;:।]+", text.strip()) if t]
