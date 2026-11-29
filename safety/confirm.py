"""Asking before risky actions, and understanding the answer.

The question says exactly what will happen ("Should I move resume_old.docx
from Downloads to the Recycle Bin?"). Only a clear yes counts:
silence, mumbling, a mixed answer or anything else is NO.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Optional

_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "haan", "han", "haa", "ha", "hoy", "ho", "ji",
        "हाँ", "हां", "हा", "हो", "होय", "जी", "ठीक", "बिलकुल", "बिल्कुल", "चलेगा", "चालेल", "proceed", "confirm",
        "confirmed", "correct", "absolutely", "theek", "thik", "bilkul", "kar", "karo", "do"}
_NO = {"no", "not", "don", "nope", "nah", "nahi", "nahin", "nai", "na", "nako", "mat", "cancel", "stop", "dont",
       "don't", "नहीं", "नही", "ना", "नको", "मत", "रहने", "राहू", "wait", "ruko", "रुको", "थांब", "never"}
_YES_PHRASES = ("go ahead", "do it", "kar do", "कर दो", "कर दे", "करा", "हो कर")


def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text.lower())
    return [w for w in re.split(r"[\s,.!?;:।\"']+", text) if w]


def is_yes(text: Optional[str]) -> bool:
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


# Per-tool questions. {name}/{where} come from a "path" argument; other {x} are args.
QUESTIONS = {
    "delete_file": {
        "en": "Should I move {name} from {where} to the Recycle Bin? Yes or no?",
        "hi": "क्या मैं {where} से {name} को रीसायकल बिन में डाल दूँ? हाँ या ना?",
        "mr": "मी {where} मधून {name} रीसायकल बिनमध्ये टाकू का? हो किंवा नाही?",
    },
    "sleep_pc": {
        "en": "Should I put the PC to sleep now? Yes or no?",
        "hi": "क्या मैं अभी पीसी को स्लीप में डाल दूँ? हाँ या ना?",
        "mr": "आत्ता पीसी स्लीपमध्ये टाकू का? हो किंवा नाही?",
    },
    "wifi": {
        "en": "Should I disconnect Wi-Fi? You'll lose internet until it's back on. Yes or no?",
        "hi": "क्या मैं वाई-फ़ाई डिस्कनेक्ट कर दूँ? इंटरनेट बंद हो जाएगा। हाँ या ना?",
        "mr": "वाय-फाय डिस्कनेक्ट करू का? इंटरनेट बंद होईल. हो किंवा नाही?",
    },
    "open_file": {
        "en": "{name} in {where} is a program. Should I run it? Yes or no?",
        "hi": "{where} में {name} एक प्रोग्राम है। क्या मैं इसे चलाऊँ? हाँ या ना?",
        "mr": "{where} मधील {name} हा प्रोग्राम आहे. तो चालवू का? हो किंवा नाही?",
    },
    "click_on": {
        "en": "Should I click {target} on the screen? Yes or no?",
        "hi": "क्या मैं स्क्रीन पर {target} पर क्लिक करूँ? हाँ या ना?",
        "mr": "स्क्रीनवर {target} वर क्लिक करू का? हो किंवा नाही?",
    },
}
QUESTIONS["forget"] = {
    "en": "Should I forget this: \"{memory}\"? Yes or no?",
    "hi": "क्या मैं यह भूल जाऊँ: \"{memory}\"? हाँ या ना?",
    "mr": "मी हे विसरू का: \"{memory}\"? हो किंवा नाही?",
}
QUESTIONS["wipe_memory"] = {
    "en": "Should I erase everything I remember about you, your to-dos and reminders? I'll keep a backup file. Yes or no?",
    "hi": "क्या मैं आपके बारे में याद सब कुछ, लिस्ट और रिमाइंडर मिटा दूँ? बैकअप फ़ाइल रखूँगी। हाँ या ना?",
    "mr": "तुमच्याबद्दल लक्षात ठेवलेलं सगळं, यादी आणि आठवणी पुसून टाकू का? बॅकअप फाइल ठेवेन. हो किंवा नाही?",
}
BROWSER_CLICK = {
    "en": "{filled}Should I click \"{name}\"? Yes or no?",
    "hi": "{filled}क्या मैं \"{name}\" दबाऊँ? हाँ या ना?",
    "mr": "{filled}\"{name}\" दाबू का? हो किंवा नाही?",
}
FILLED = {"en": "I've filled in: {x}. ", "hi": "मैंने भरा है: {x}। ", "mr": "मी भरलं आहे: {x}. "}


def _browser_question(args: dict, lang: str) -> str:
    """Before submitting/sending/posting: read back exactly what is filled in."""
    from browser import classify
    from browser.controller import controller
    from tools.browser import filled_summary
    el = classify.element(controller.snapshot, args.get("ref")) or {}
    items = filled_summary()
    shown = ", ".join(f"{k}: {v}" for k, v in items[:8])
    if len(items) > 8:
        shown += {"en": f", and {len(items) - 8} more", "hi": f", और {len(items) - 8} और",
                  "mr": f", आणि आणखी {len(items) - 8}"}[lang]
    filled = (FILLED.get(lang) or FILLED["en"]).format(x=shown) if items else ""
    return (BROWSER_CLICK.get(lang) or BROWSER_CLICK["en"]).format(filled=filled, name=el.get("name") or "it")


QUESTIONS["forget_skill"] = {
    "en": "Should I forget how to \"{skill}\"? Yes or no?",
    "hi": "क्या मैं \"{skill}\" करने का तरीका भूल जाऊँ? हाँ या ना?",
    "mr": "मी \"{skill}\" करण्याची पद्धत विसरू का? हो किंवा नाही?",
}
QUESTIONS["start_with_windows"] = {
    "en": "Should I change whether Onyx starts by itself when you sign in to Windows? Yes or no?",
    "hi": "क्या मैं बदल दूँ कि ओनिक्स विंडोज़ में साइन इन करते ही अपने-आप शुरू हो या नहीं? हाँ या ना?",
    "mr": "विंडोजमध्ये साइन इन केल्यावर ओनिक्स आपोआप सुरू व्हावं की नाही, ते बदलू का? हो किंवा नाही?",
}
GENERIC = {
    "en": "I'm about to {what}. Should I go ahead? Yes or no?",
    "hi": "मैं यह करने वाली हूँ: {what}। करूँ? हाँ या ना?",
    "mr": "मी हे करणार आहे: {what}. करू का? हो किंवा नाही?",
}
_FOLDER_NAMES = {
    "hi": {"Downloads": "डाउनलोड्स", "Documents": "डॉक्यूमेंट्स", "Desktop": "डेस्कटॉप", "Pictures": "पिक्चर्स"},
    "mr": {"Downloads": "डाउनलोड्स", "Documents": "डॉक्युमेंट्स", "Desktop": "डेस्कटॉप", "Pictures": "पिक्चर्स"},
}


def _where(path: str, lang: str) -> tuple[str, str]:
    """(file name, folder name) for a path or bare name, resolved like the tool would."""
    p = Path(str(path))
    try:
        from tools.files import _locate
        p = _locate(str(path))
    except Exception:
        pass
    folder = p.parent.name or str(p.parent)
    return p.name or str(path), _FOLDER_NAMES.get(lang, {}).get(folder, folder)


def question(tool: str, args: dict, english: str, lang: str) -> str:
    """The spoken question for a risky tool call."""
    shown = dict(args)
    if "path" in args:
        shown["name"], shown["where"] = _where(args["path"], lang)
    if tool == "browser_click":
        try:
            return _browser_question(args, lang if lang in ("en", "hi", "mr") else "en")
        except Exception:
            pass
    if tool == "forget_skill":
        try:
            from skills import store
            s = store.find_by_name(args["name"]) if args.get("name") else store.last_used()
            shown["skill"] = (s.examples[0] if s and s.examples else s.name) if s else args.get("name", "")
        except Exception:
            shown["skill"] = args.get("name", "")
    if tool == "forget":
        try:
            from tools.memory import resolve_forget
            m = resolve_forget(args.get("what", ""))
            shown["memory"] = m.text if m else args.get("what", "")
        except Exception:
            shown["memory"] = args.get("what", "")
    t = QUESTIONS.get(tool)
    if t:
        try:
            return (t.get(lang) or t["en"]).format(**shown)
        except (KeyError, IndexError):
            pass
    return (GENERIC.get(lang) or GENERIC["en"]).format(what=english)
