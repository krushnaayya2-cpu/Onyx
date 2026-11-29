"""Which language is this? Per sentence, for English, Hindi, Marathi and
Hinglish (Hindi/Marathi written in Latin letters).

Whisper often hears Marathi as Hindi (same script, related words), and
labels Hinglish as English. Marker words settle it: "आहे/नाही/काय/झालं"
are Marathi, "है/नहीं/क्या/करो" are Hindi, "hai/nahi/kya/karo" are Hinglish.
A command's language is the majority over its sentences (by length).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

_DEV = re.compile(r"[ऀ-ॿ]")
_LAT = re.compile(r"[A-Za-z]")
_SPLIT = re.compile(r"(?<=[.!?।॥])\s+|\n+")
_WORD = re.compile(r"[\wऀ-ॿ']+", re.UNICODE)

MR = {"आहे", "आहेत", "नाही", "नाहीत", "काय", "कसा", "कशी", "कसं", "झालं", "झाला", "झाली", "होतं", "होता", "मी", "तू",
      "तुम्ही", "आम्ही", "माझा", "माझी", "माझं", "माझे", "तुझा", "तुमचा", "आणि", "पण", "उद्या", "परवा", "आज",
      "सकाळी", "दुपारी", "संध्याकाळी", "रात्री", "वाजता", "कर", "करा", "दे", "द्या", "सांग", "सांगा", "उघड", "उघडा",
      "बंद", "लाव", "लावा", "बघ", "बघा", "हवं", "हवा", "हवी", "नको", "मला", "तुला", "त्याला", "तिला", "इथे", "तिथे",
      "किती", "कुठे", "केव्हा", "कोण", "हो", "होय", "जा", "ये", "चल", "थांब", "थांबा", "शिकलीस", "करून", "आठवण",
      "उठव", "यादी", "यादीत", "पाठव", "विचार", "लक्षात", "हळू", "हळूहळू", "जलद", "पटपट", "लवकर", "खूप",
      "थोडं", "थोडा", "आपण", "नंतर", "आत्ता", "आता"}
HI = {"है", "हैं", "था", "थी", "थे", "नहीं", "क्या", "कैसे", "कैसा", "मैं", "मेरा", "मेरी", "मेरे", "तुम", "आप", "आपका",
      "और", "लेकिन", "कल", "परसों", "सुबह", "दोपहर", "शाम", "रात", "बजे", "करो", "कीजिए", "करना", "दो", "दीजिए",
      "बताओ", "बताइए", "खोलो", "खोलिए", "चलाओ", "दिखाओ", "रखना", "मुझे", "तुम्हें", "उसे", "यहाँ", "वहाँ", "कितना",
      "कितने", "कहाँ", "कब", "कौन", "हाँ", "हां", "जाओ", "आओ", "रुको", "गया", "गई", "रहा", "रही", "रहे", "को", "से",
      "में", "का", "की", "के", "भी", "ही", "दिलाना", "याद"}
# Hinglish / Latin Marathi words that don't occur in English.
HI_LATIN = {"hai", "hain", "nahi", "nahin", "kya", "kaise", "mera", "meri", "mere", "mujhe", "tum", "aap", "aur",
            "lekin", "kal", "parso", "subah", "dopahar", "sham", "shaam", "raat", "baje", "karo", "kijiye", "karna",
            "batao", "kholo", "chalao", "dikhao", "rakhna", "yaad", "dilana", "kitna", "kitne", "kahan", "kab",
            "kaun", "haan", "jao", "ruko", "gaya", "gayi", "raha", "rahi", "ko", "se", "mein", "ka", "ki", "ke",
            "bhi", "hi", "accha", "acha", "theek", "thik", "wala", "wali", "abhi", "bahut", "chahiye", "pe", "par"}
MR_LATIN = {"aahe", "ahe", "nahi", "kay", "kasa", "kashi", "zala", "zhala", "jhala", "mi", "tu", "tumhi", "majha",
            "maza", "mazi", "tujha", "ani", "aani", "pan", "udya", "parva", "sakali", "dupari", "sandhyakali",
            "ratri", "vajta", "kar", "kara", "de", "dya", "sang", "sanga", "ughad", "ughda", "lav", "lava", "bagh",
            "hava", "havi", "nako", "mala", "tula", "ithe", "tithe", "kiti", "kuthe", "kevha", "kon", "ho", "hoy",
            "chal", "thamb", "thamba", "aathvan", "uthav", "yadit"}
# Words both Latin lists share: they say "not English", but not which one.
_SHARED = HI_LATIN & MR_LATIN


def _nfc(t: str) -> str:
    return unicodedata.normalize("NFC", t)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SPLIT.split(_nfc(text or "")) if s.strip()]


def detect_sentence(text: str, hint: Optional[str] = None) -> tuple[str, float]:
    """(language, confidence 0..1) of one sentence."""
    t = _nfc(text)
    dev, lat = len(_DEV.findall(t)), len(_LAT.findall(t))
    words = [w.lower() for w in _WORD.findall(t)]
    if not words:
        return (hint or "en"), 0.0
    if dev >= lat:
        mr = sum(w in MR for w in words)
        hi = sum(w in HI for w in words)
        # Marathi verb endings: करतो/करते/केलं/जातोय/आहेस...
        mr += sum(bool(re.search(r"(?:तो|ते|तात|लं|लेलं|तोय|तेय|ेस|ायचं|ायचा|ायची)$", w)) for w in words) * 0.5
        hi += sum(bool(re.search(r"(?:ता|ती|ते|ूँगा|ूँगी|ेंगे|िए|ाइए)$", w)) and w not in MR for w in words) * 0.3
        if mr == hi == 0:
            return (hint if hint in ("hi", "mr") else "hi"), 0.3
        lang = "mr" if mr > hi else "hi" if hi > mr else (hint if hint in ("hi", "mr") else "hi")
        return lang, min(1.0, abs(mr - hi) / max(1.0, len(words) / 2) + 0.4)
    hl = sum(w in HI_LATIN for w in words)
    ml = sum(w in MR_LATIN and w not in _SHARED for w in words)
    hl_only = sum(w in HI_LATIN and w not in _SHARED for w in words)
    if hl + ml < max(1, len(words) * 0.2):
        return "en", min(1.0, 0.5 + 0.1 * len(words))
    if ml > hl_only:
        return "mr", 0.6
    return "hi", 0.6


def detect(text: str, hint: Optional[str] = None) -> str:
    """Language of a whole command: the majority over its sentences (by length)."""
    votes: dict[str, float] = {}
    for s in sentences(text) or [text]:
        lang, conf = detect_sentence(s, hint)
        votes[lang] = votes.get(lang, 0.0) + len(s) * (0.5 + conf)
    if not votes:
        return hint or "en"
    best = max(votes, key=votes.get)
    # Whisper's own guess wins a close call between Hindi and Marathi.
    if hint in ("hi", "mr") and best in ("hi", "mr") and hint != best:
        other = votes.get(hint, 0.0)
        if other >= 0.8 * votes[best]:
            return hint
    return best


def script_lang(text: str, default: str) -> str:
    """For choosing a voice: English voice for Latin-script sentences, else the reply language."""
    t = _nfc(text)
    dev, lat = len(_DEV.findall(t)), len(_LAT.findall(t))
    if lat > 3 * max(dev, 1) and detect_sentence(t)[0] == "en":
        return "en"
    if dev > lat and default == "en":
        return detect_sentence(t)[0]
    return default
