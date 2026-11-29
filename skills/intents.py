"""'Show my skills', 'forget that skill', 'do it differently next time' in three languages."""
from __future__ import annotations

import re
import unicodedata


def _rx(p):
    return re.compile(unicodedata.normalize("NFC", p), re.IGNORECASE)


SHOW = [("en", _rx(r"\b(?:show|list|what are|tell me)\s+(?:me\s+)?(?:my|your|the)\s+skills\b|^(?:my\s+)?skills$|"
                   r"\bwhat have you learn(?:ed|t)\b")),
        ("hi", _rx(r"(?:मेरी|आपकी|तुम्हारी|अपनी)\s+स्किल्स?|स्किल्स?\s+(?:दिखाओ|बताओ)|क्या क्या सीखा")),
        ("mr", _rx(r"(?:माझी|तुझी|तुमची)\s+(?:कौशल्ये|स्किल्स)|(?:कौशल्ये|स्किल्स)\s+दाखव|काय काय शिकलीस"))]
FORGET = [("en", _rx(r"^(?:please\s+)?forget (?:that|this|the last) skill$")),
          ("en", _rx(r"^(?:please\s+)?forget (?:the )?skill (?:for |called |to )?(.+)$")),
          ("hi", _rx(r"^(?:वो|वह|ये|यह)\s+स्किल\s+भूल\s+जाओ$")),
          ("hi", _rx(r"^(.+?)\s+वाली\s+स्किल\s+भूल\s+जाओ$")),
          ("mr", _rx(r"^(?:ते|हे)\s+(?:कौशल्य|स्किल)\s+विसर$")),
          ("mr", _rx(r"^(.+?)चं\s+(?:कौशल्य|स्किल)\s+विसर$"))]
REDO = [("en", _rx(r"\b(?:do it|do that|do this)\s+(?:differently|another way|a different way)(?:\s+next time)?\b|"
                   r"^next time,? do it differently$")),
        ("hi", _rx(r"अगली बार (?:अलग|दूसरे) (?:तरीके|ढंग) से")),
        ("mr", _rx(r"पुढच्या वेळी (?:वेगळ्या|दुसऱ्या) (?:पद्धतीने|प्रकारे)"))]

LIST = {"en": "I've learned {n} skills: {x}.", "hi": "मैंने {n} स्किल्स सीखी हैं: {x}।",
        "mr": "मी {n} कौशल्ये शिकले आहे: {x}."}
NONE = {"en": "I haven't learned any skills yet. When I finish a task with several steps, I remember how.",
        "hi": "मैंने अभी कोई स्किल नहीं सीखी। कई कदमों वाला काम पूरा करने पर मैं तरीका याद रख लेती हूँ।",
        "mr": "मी अजून कोणतंही कौशल्य शिकले नाही. अनेक पायऱ्यांचं काम पूर्ण केल्यावर मी पद्धत लक्षात ठेवते."}
FORGOT = {"en": "Okay, I've forgotten that skill.", "hi": "ठीक है, वह स्किल भूल गई।", "mr": "ठीक आहे, ते कौशल्य विसरले."}
REDONE = {"en": "Okay, next time I'll work it out again a different way.",
          "hi": "ठीक है, अगली बार दूसरे तरीके से करूँगी।", "mr": "ठीक आहे, पुढच्या वेळी वेगळ्या पद्धतीने करेन."}


def _list_reply(data, lang):
    items = data or []
    if not items:
        return NONE.get(lang, NONE["en"])
    return LIST.get(lang, LIST["en"]).format(n=len(items), x="; ".join(items[:8]))


def match(text: str, hint: str):
    from intents import Intent
    t = unicodedata.normalize("NFC", text).strip().rstrip(".!?।").strip()
    for lang, rx in SHOW:
        if rx.search(t):
            return Intent("list_skills", {}, lang, reply_fn=_list_reply)
    for lang, rx in FORGET:
        m = rx.match(t)
        if m:
            name = m.group(1) if m.groups() else ""
            from intents import localized
            return Intent("forget_skill", {"name": name or ""}, lang, localized(FORGOT, lang))
    for lang, rx in REDO:
        if rx.search(t):
            from intents import localized
            return Intent("redo_skill", {}, lang, localized(REDONE, lang))
    return None
