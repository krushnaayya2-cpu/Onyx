"""Instant answers for simple commands, without waiting for the model.

"open notepad" / "नोटपैड खोलो" / "नोटपॅड उघड" -> open_app, plus a reply in the
same language. Anything not matched here goes to the brain.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import config
import tools
from voice.text import normalize, tokens

# Normalised (see voice.text.normalize) verbs that mean "open"/"start".
_OPEN_EN = {"open", "start", "launch", "run"}
_OPEN_HI = {"kholo", "khol", "kholiye", "kholna", "kholdo", "chalu", "chalao", "shuru", "khlo", "khl", "kholo"}
_OPEN_MR = {"ughad", "ughda", "ughada", "ughd", "ughdaa", "chalu", "suru"}
_FILLER = {"please", "the", "app", "application", "for", "me", "can", "you", "kar", "karo", "do", "de", "na",
           "jara", "zara", "plz", "ko", "la", "ला", "को", "करो", "दो", "ना", "जरा", "कर", "app", "ap", "ऐप", "अॅप"}

REPLIES = {
    "en": "Opening {app}.",
    "hi": "{app} खोल रही हूँ।",
    "mr": "{app} उघडते.",
}
FAIL = {
    "en": "Sorry, I can't open {app}.",
    "hi": "माफ़ कीजिए, मैं {app} नहीं खोल पाई।",
    "mr": "माफ करा, मला {app} उघडता आलं नाही.",
}


@dataclass
class Intent:
    tool: str
    args: dict
    lang: str
    reply: str


def _verb_lang(word: str) -> Optional[str]:
    n = normalize(word)
    # Devanagari verbs lose their vowels in normalize(): "खोलो" -> "kholo", "उघड" -> "ughd".
    if n in _OPEN_EN and word.isascii():
        return "en"
    if n in ("opn", "opan") and not word.isascii():
        return "hinglish"  # "ओपन करो" / "ओपन कर": language comes from Whisper
    if n in _OPEN_MR or n.startswith("ughd"):
        return "mr"
    if n in _OPEN_HI or n.startswith("khol"):
        return "hi"
    return None


def match(text: str, lang_hint: str = "en") -> Optional[Intent]:
    words = tokens(text)
    if not words or len(words) > 6:
        return None  # long sentences are real requests for the brain
    verb_i, verb_lang = None, None
    for i, w in enumerate(words):
        vl = _verb_lang(w)
        if vl:
            verb_i, verb_lang = i, vl
            break
    if verb_i is None:
        return None
    rest = [w for j, w in enumerate(words) if j != verb_i and normalize(w) not in _FILLER and w not in _FILLER]
    if not rest:
        return None
    app = tools.find_app(" ".join(rest))
    if app is None:
        return None
    # The verb tells us the language; a Devanagari "chalu" could be either, so trust Whisper there.
    lang = verb_lang
    if lang == "hinglish":
        lang = lang_hint if lang_hint in ("hi", "mr") else "hi"
    elif lang in ("hi", "mr") and lang_hint in ("hi", "mr") and normalize(words[verb_i]) in {"chalu", "suru"}:
        lang = lang_hint
    if lang not in config.LANGUAGES:
        lang = config.DEFAULT_LANG
    return Intent("open_app", {"name": app}, lang, REPLIES[lang].format(app=_display(app, lang)))


_NAMES = {
    "hi": {"notepad": "नोटपैड", "calculator": "कैलकुलेटर", "chrome": "क्रोम", "settings": "सेटिंग्स"},
    "mr": {"notepad": "नोटपॅड", "calculator": "कॅल्क्युलेटर", "chrome": "क्रोम", "settings": "सेटिंग्ज"},
}


def _display(app: str, lang: str) -> str:
    return _NAMES.get(lang, {}).get(app, app.capitalize())


def fail_reply(app: str, lang: str) -> str:
    return FAIL.get(lang, FAIL["en"]).format(app=_display(app, lang))
