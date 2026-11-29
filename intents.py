"""Instant answers for everyday commands, without waiting for the model.

Covers English, Hindi, Marathi and Hinglish phrasings of: open/close/switch
app, volume, brightness, media keys, YouTube, screenshot, lock, time,
battery and window moves. Anything not matched here goes to the brain.
Patterns are deliberately conservative: a miss just costs a model call,
a wrong match would do the wrong thing.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Optional

import config
from tools import apps
from voice.text import normalize, tokens


@dataclass
class Intent:
    tool: str
    args: dict
    lang: str
    reply: str = ""  # said after the tool succeeds (empty: use reply_fn)
    reply_fn: Optional[Callable[[object, str], str]] = field(default=None, repr=False)
    app: str = ""  # for failure messages

    def success_reply(self, data) -> str:
        return self.reply_fn(data, self.lang) if self.reply_fn else self.reply


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def _rx(pattern: str) -> re.Pattern:
    return re.compile(_nfc(pattern), re.IGNORECASE)


# ---------------------------------------------------------------------------
# Phrase rules: (lang, regex). lang "dev" = Devanagari shared by Hindi and
# Marathi; Whisper's guess decides. Hinglish in Latin script counts as "hi".
# ---------------------------------------------------------------------------

VOL = r"(?:volume|आवाज़?|वॉल्यूम|व्हॉल्यूम|awaa?z|aawaaz)"
BRI = r"(?:brightness|ब्राइटनेस|ब्राईटनेस|ब्राइटनेस|रोशनी|roshni)"
SONG_HI = r"(?:गाना|गाने|म्यूजिक|म्यूज़िक|वीडियो|gaana|gana|gaane|music|song)"
SONG_MR = r"(?:गाणं|गाणे|गाण|म्युझिक|व्हिडिओ)"
SONG_EN = r"(?:music|song|track|video|playback|it)"

RULES: list[tuple[str, str, list[tuple[str, re.Pattern]]]] = [
    # (name, tool, patterns)
    ("unmute", "set_volume", [("en", _rx(r"\bunmute\b")), ("dev", _rx(r"अनम्यूट|अनम्युट"))]),
    ("mute", "set_volume", [
        ("en", _rx(r"^(?:please )?mute\b|\bmute (?:the )?(?:sound|volume|audio|speakers?|pc|computer)\b")),
        ("hi", _rx(r"म्यूट (?:करो|कर दो|कीजिए)|mute (?:karo|kar do)|" + VOL + r" बंद (?:करो|कर दो)")),
        ("mr", _rx(r"म्यूट (?:कर|करा)\b|आवाज बंद (?:कर|करा)\b")),
    ]),
    ("volume_to", "set_volume", [("any", _rx(VOL + r"\D{0,20}?(\d{1,3})\s*(?:%|percent|प्रतिशत|टक्के)?"))]),
    ("volume_up", "set_volume", [
        ("en", _rx(r"\b(?:volume up|turn (?:it |the volume |the sound )?up|increase (?:the )?volume|"
                   r"raise (?:the )?volume|louder)\b")),
        ("hi", _rx(VOL + r"\s*(?:थोड़ा\s*)?(?:बढ़ाओ|बढ़ा दो|बढ़ाइए|तेज़ करो|तेज करो|badhao|badha do|tez karo)")),
        ("mr", _rx(r"(?:आवाज|वॉल्यूम|व्हॉल्यूम)\s*(?:वाढव|वाढवा|मोठा कर|जास्त कर)")),
    ]),
    ("volume_down", "set_volume", [
        ("en", _rx(r"\b(?:volume down|turn (?:it |the volume |the sound )?down|decrease (?:the )?volume|"
                   r"lower (?:the )?volume|quieter)\b")),
        ("hi", _rx(VOL + r"\s*(?:थोड़ा\s*)?(?:कम करो|कम कर दो|कम कीजिए|धीमा करो|kam karo|kam kar do)")),
        ("mr", _rx(r"(?:आवाज|वॉल्यूम|व्हॉल्यूम)\s*(?:कमी कर|कमी करा|हळू कर)")),
    ]),
    ("brightness_to", "set_brightness", [("any", _rx(BRI + r"\D{0,20}?(\d{1,3})\s*(?:%|percent|प्रतिशत|टक्के)?"))]),
    ("brightness_up", "set_brightness", [
        ("en", _rx(r"\b(?:brightness up|increase (?:the )?brightness|brighter|make (?:the )?screen brighter)\b")),
        ("hi", _rx(BRI + r"\s*(?:बढ़ाओ|बढ़ा दो|badhao)")),
        ("mr", _rx(BRI + r"\s*(?:वाढव|वाढवा)")),
    ]),
    ("brightness_down", "set_brightness", [
        ("en", _rx(r"\b(?:brightness down|decrease (?:the )?brightness|lower (?:the )?brightness|dimmer|"
                   r"dim the screen)\b")),
        ("hi", _rx(BRI + r"\s*(?:कम करो|कम कर दो|kam karo)")),
        ("mr", _rx(BRI + r"\s*(?:कमी कर|कमी करा)")),
    ]),
    ("youtube", "youtube_search", [
        ("en", _rx(r"^(?:play|search(?: for)?|find|show me)\s+(.+?)\s+on youtube$")),
        ("hi", _rx(r"^(?:youtube|यूट्यूब) (?:pe|par|पर|पे) (.+?) (?:chalao|lagao|bajao|dikhao|search karo|"
                   r"चलाओ|लगाओ|बजाओ|दिखाओ|सर्च करो)$")),
        ("hi", _rx(r"^(.+?) (?:youtube|यूट्यूब) (?:pe|par|पर|पे) (?:chalao|lagao|bajao|dikhao|"
                   r"चलाओ|लगाओ|बजाओ|दिखाओ)$")),
        ("mr", _rx(r"^(?:यूट्यूबवर|youtube var) (.+?) (?:लाव|लावा|शोध|शोधा|चालू कर|सुरू कर|lav|laav)$")),
        ("mr", _rx(r"^(.+?) (?:यूट्यूबवर|youtube var) (?:लाव|लावा|शोध|शोधा|चालू कर|सुरू कर|lav|laav)$")),
    ]),
    ("next", "media_control", [
        ("en", _rx(r"\b(?:next |skip (?:this |the )?)" + SONG_EN + r"\b|^(?:next|skip)$")),
        ("hi", _rx(r"(?:अगला|अगले|agla|agle) " + SONG_HI)),
        ("mr", _rx(r"(?:पुढचं|पुढचे|पुढील|पुढचा) " + SONG_MR)),
    ]),
    ("previous", "media_control", [
        ("en", _rx(r"\b(?:previous|last) " + SONG_EN + r"\b|^previous$")),
        ("hi", _rx(r"(?:पिछला|पिछले|pichla|pichle) " + SONG_HI)),
        ("mr", _rx(r"(?:मागचं|मागचे|मागील|मागचा) " + SONG_MR)),
    ]),
    ("pause", "media_control", [
        # A bare "stop" is the kill switch (Phase 3), never "pause the music".
        ("en", _rx(r"^pause(?: (?:the )?" + SONG_EN + r")?$|\b(?:pause|stop) (?:the )?" + SONG_EN + r"\b")),
        ("hi", _rx(SONG_HI + r" (?:रोको|रोक दो|बंद करो|पॉज़ करो|पॉज करो|roko|rok do|band karo|pause karo)")),
        ("mr", _rx(SONG_MR + r" (?:थांबव|थांबवा|बंद कर|बंद करा|पॉज कर)")),
    ]),
    ("play", "media_control", [
        ("en", _rx(r"^(?:play|resume)(?: (?:the )?" + SONG_EN + r")?$|\bresume (?:the )?" + SONG_EN + r"\b")),
        ("hi", _rx(SONG_HI + r" (?:चलाओ|चालू करो|बजाओ|फिर से चलाओ|chalao|bajao|chalu karo)$")),
        ("mr", _rx(SONG_MR + r" (?:लाव|लावा|चालू कर|सुरू कर)$")),
    ]),
    ("screenshot", "take_screenshot", [
        ("en", _rx(r"\b(?:take|grab|capture|save)(?: a)? screen ?shot\b|^screen ?shot$")),
        ("hi", _rx(r"(?:स्क्रीनशॉट|screenshot|screen shot) (?:लो|ले लो|लीजिए|लेलो|lo|le lo)")),
        ("mr", _rx(r"(?:स्क्रीनशॉट|screenshot) (?:घे|घ्या|काढ|काढा)")),
    ]),
    ("lock", "lock_screen", [
        ("en", _rx(r"\block (?:the |my )?(?:screen|pc|computer|laptop|system)\b")),
        ("hi", _rx(r"(?:स्क्रीन|कंप्यूटर|कम्प्यूटर|पीसी|लैपटॉप|screen|pc|laptop) (?:लॉक|lock) (?:करो|कर दो|karo|kar do)")),
        ("mr", _rx(r"(?:स्क्रीन|कॉम्प्युटर|पीसी|लॅपटॉप) लॉक (?:कर|करा)")),
    ]),
    ("time", "get_time", [
        ("en", _rx(r"\bwhat(?:'s| is) the time\b|\bwhat time is it\b|^time$|\bcurrent time\b")),
        ("hi", _rx(r"कितने बजे|टाइम क्या|समय क्या|kitne baje|time kya")),
        ("mr", _rx(r"किती वाजले|वेळ काय|किती वाजलेत")),
    ]),
    ("battery", "system_status", [
        ("en", _rx(r"\bbattery\b")),
        ("hi", _rx(r"बैटरी")),
        ("mr", _rx(r"बॅटरी")),
    ]),
    ("show_desktop", "window_action", [
        ("en", _rx(r"\bshow (?:me )?(?:the )?desktop\b|\bminimi[sz]e (?:all|everything)\b")),
        ("hi", _rx(r"(?:डेस्कटॉप दिखाओ|सब (?:कुछ )?(?:मिनिमाइज़|मिनिमाइज|छोटा) करो)")),
        ("mr", _rx(r"(?:डेस्कटॉप दाखव|सगळं (?:मिनिमाइझ|लहान) कर)")),
    ]),
    ("window", "window_action", [
        ("en", _rx(r"^(minimi[sz]e|maximi[sz]e|restore)(?: (?:this|the|current|that))?(?: (.+?))?(?: window)?$")),
        ("en", _rx(r"^snap (?:(?:this|the) )?(?:(.+?) )?(?:window )?(?:to (?:the )?)?(left|right)$")),
        ("hi", _rx(r"(?:विंडो|window) (?:को )?(छोटी|छोटा|बड़ी|बड़ा|मिनिमाइज़|मिनिमाइज|मैक्सिमाइज़|मैक्सिमाइज) (?:करो|कर दो)")),
        ("mr", _rx(r"(?:विंडो|window) (लहान|मोठी|मोठं|मिनिमाइझ|मॅक्सिमाइझ) (?:कर|करा)")),
    ]),
]

# --- spoken replies -----------------------------------------------------------

REPLIES = {
    "open": {"en": "Opening {app}.", "hi": "{app} खोल रही हूँ।", "mr": "{app} उघडते."},
    "close": {"en": "Closing {app}.", "hi": "{app} बंद कर रही हूँ।", "mr": "{app} बंद करते."},
    "switch": {"en": "Here's {app}.", "hi": "यह रहा {app}।", "mr": "हे घ्या {app}."},
    "volume": {"en": "Volume {v}.", "hi": "आवाज़ {v}।", "mr": "आवाज {v}."},
    "mute": {"en": "Muted.", "hi": "म्यूट कर दिया।", "mr": "म्यूट केलं."},
    "unmute": {"en": "Sound is back on.", "hi": "आवाज़ वापस चालू है।", "mr": "आवाज परत चालू आहे."},
    "brightness": {"en": "Brightness {v}.", "hi": "ब्राइटनेस {v}।", "mr": "ब्राइटनेस {v}."},
    "media": {"en": "Done.", "hi": "हो गया।", "mr": "झालं."},
    "next": {"en": "Next one.", "hi": "अगला गाना।", "mr": "पुढचं गाणं."},
    "previous": {"en": "Going back.", "hi": "पिछला गाना।", "mr": "मागचं गाणं."},
    "youtube": {"en": "Searching YouTube for {q}.", "hi": "यूट्यूब पर {q} ढूँढ रही हूँ।",
                "mr": "यूट्यूबवर {q} शोधते."},
    "screenshot": {"en": "Screenshot saved.", "hi": "स्क्रीनशॉट सेव हो गया।", "mr": "स्क्रीनशॉट सेव्ह झाला."},
    "lock": {"en": "Locking the screen.", "hi": "स्क्रीन लॉक कर रही हूँ।", "mr": "स्क्रीन लॉक करते."},
    "window": {"en": "Done.", "hi": "हो गया।", "mr": "झालं."},
    "desktop": {"en": "Here's your desktop.", "hi": "यह रहा डेस्कटॉप।", "mr": "हा डेस्कटॉप."},
}
FAIL = {
    "open": {"en": "Sorry, I can't open {app}.", "hi": "माफ़ कीजिए, मैं {app} नहीं खोल पाई।",
             "mr": "माफ करा, मला {app} उघडता आलं नाही."},
    "close": {"en": "{app} isn't open.", "hi": "{app} खुला नहीं है।", "mr": "{app} उघडलेलं नाही."},
    "generic": {"en": "Sorry, that didn't work.", "hi": "माफ़ कीजिए, वह नहीं हो पाया।", "mr": "माफ करा, ते जमलं नाही."},
}

_NAMES = {
    "hi": {"notepad": "नोटपैड", "calculator": "कैलकुलेटर", "chrome": "क्रोम", "settings": "सेटिंग्स"},
    "mr": {"notepad": "नोटपॅड", "calculator": "कॅल्क्युलेटर", "chrome": "क्रोम", "settings": "सेटिंग्ज"},
}


class Localized(str):
    """A reply that knows how to say itself in another language (fixed reply language)."""
    regen = None


def localized(table: dict, lang: str, **kw) -> "Localized":
    """table[lang] formatted with kw; callables in kw get the language (e.g. app names)."""
    vals = {k: (v(lang) if callable(v) else v) for k, v in kw.items()}
    s = Localized((table.get(lang) or table["en"]).format(**vals))
    s.regen = lambda l: localized(table, l, **kw)
    return s


def _r(key: str, lang: str, **kw) -> str:
    return localized(REPLIES.get(key, REPLIES["media"]), lang, **kw)


def _display(app: str, lang: str) -> str:
    return _NAMES.get(lang, {}).get(app, app if app[:1].isupper() else app.capitalize())


def fail_reply(intent: "Intent") -> str:
    kind = "open" if intent.tool == "open_app" else "close" if intent.tool == "close_app" else "generic"
    t = FAIL[kind]
    return t.get(intent.lang, t["en"]).format(app=_display(intent.app, intent.lang))


def _time_reply(data, lang: str) -> str:
    import datetime as dt
    now = dt.datetime.fromisoformat(data) if isinstance(data, str) else dt.datetime.now()
    hm = now.strftime("%I:%M").lstrip("0")
    if lang == "hi":
        return f"अभी {hm} बजे हैं।"
    if lang == "mr":
        return f"आता {hm} वाजले आहेत."
    return f"It's {now.strftime('%I:%M %p').lstrip('0')}."


def _battery_reply(data, lang: str) -> str:
    d = data if isinstance(data, dict) else {}
    if "battery" not in d:
        return {"en": "This PC has no battery; it's plugged in.", "hi": "इस पीसी में बैटरी नहीं है।",
                "mr": "या पीसीला बॅटरी नाही."}.get(lang, "This PC has no battery.")
    p, ch = d["battery"], d.get("charging")
    if lang == "hi":
        return f"बैटरी {p} प्रतिशत है" + (", चार्ज हो रही है।" if ch else "।")
    if lang == "mr":
        return f"बॅटरी {p} टक्के आहे" + (", चार्ज होत आहे." if ch else ".")
    return f"Battery is at {p} percent" + (" and charging." if ch else ".")


def _level_reply(key: str):
    def fn(data, lang: str) -> str:
        v = f"{data}%" if isinstance(data, (int, float)) else ""
        return _r(key, lang, v=v).replace(" .", ".").replace(" ।", "।")
    return fn


# --- app verbs (open / close / switch) ------------------------------------------

_OPEN_EN = {"open", "start", "launch", "run"}
_OPEN_HI = {"kholo", "khol", "kholiye", "kholna", "kholdo", "chalu", "chalao", "shuru", "khlo", "khl"}
_OPEN_MR = {"ughad", "ughda", "ughada", "ughd", "ughdaa", "chalu", "suru"}
_FILLER = {"please", "the", "app", "application", "for", "me", "can", "you", "kar", "karo", "do", "de", "na",
           "jara", "zara", "plz", "ko", "la", "ला", "को", "करो", "दो", "ना", "जरा", "कर", "करा", "ap", "ऐप",
           "अॅप", "dena", "दे", "द्या", "this", "my", "all", "windows", "window"}
_SUFFIXES = ("वर", "पर", "ला", "मध्ये", "मे", "में")


def _verb(word: str, next_word: str) -> Optional[tuple[str, str]]:
    """(action, lang) for a verb word, or None."""
    n = normalize(word)
    low = word.lower()
    if word.isascii():
        if n in _OPEN_EN:
            return "open", "en"
        if n in ("close", "quit", "exit"):
            return "close", "en"
        if n in ("kholo", "kholiye", "khol"):
            return "open", "hi"
        if n == "band" and next_word.lower() in ("karo", "kar", "kardo", "kijiye"):
            return "close", "hi"
        if n == "ughad" or n == "ughda":
            return "open", "mr"
        return None
    if n in ("opn", "opan"):
        return "open", "hinglish"  # "ओपन करो" / "ओपन कर"
    if low == "बंद" and next_word in ("करो", "कर", "करा", "कीजिए", "करदो"):
        return "close", "hinglish"
    if n in ("klos", "kloj"):  # क्लोज़ करो
        return "close", "hinglish"
    if n in _OPEN_MR or n.startswith("ughd"):
        return "open", "mr"
    if n in _OPEN_HI or n.startswith("khol"):
        return "open", "hi"
    return None


def _strip_suffix(w: str) -> str:
    for s in _SUFFIXES:
        if w.endswith(s) and len(w) > len(s) + 1:
            return w[: -len(s)]
    return w


def _app_intent(text: str, lang_hint: str) -> Optional[Intent]:
    words = tokens(text)
    if not words or len(words) > 6:
        return None
    low = " ".join(w.lower() for w in words)
    action, lang, verb_at = None, None, set()

    # switch: "switch to X", "go to X", "X पर जाओ", "X वर जा"
    m = re.match(r"^(?:switch|go|change) to (.+)$", low) or re.match(r"^bring up (.+)$", low)
    if m:
        action, lang, rest = "switch", "en", m.group(1).split()
    else:
        m = re.match(_nfc(r"^(.+?) (?:पर|पे|pe|par) (?:जाओ|jao|चलो)$"), low)
        m2 = re.match(_nfc(r"^(.+?)(?:वर| वर) (?:जा|जा ना)$"), low)
        if m:
            action, lang, rest = "switch", "hi", m.group(1).split()
        elif m2:
            action, lang, rest = "switch", "mr", m2.group(1).split()
        else:
            rest = None
            for i, w in enumerate(words):
                nxt = words[i + 1] if i + 1 < len(words) else ""
                v = _verb(w, nxt)
                if v:
                    action, lang = v
                    verb_at = {i}
                    if action == "close" and (w.lower() in ("band", "बंद")):
                        verb_at.add(i + 1)
                    break
            if action is None:
                return None
            rest = [w for j, w in enumerate(words) if j not in verb_at]
    rest = [_strip_suffix(w) for w in rest if normalize(w) not in _FILLER and w not in _FILLER]
    if not rest:
        return None
    app = apps.find_app(" ".join(rest))
    if app is None:
        return None
    if lang == "hinglish":
        lang = lang_hint if lang_hint in ("hi", "mr") else "hi"
    elif lang in ("hi", "mr") and lang_hint in ("hi", "mr") and normalize(words[min(verb_at or {0})]) in ("chalu", "suru"):
        lang = lang_hint
    tool = {"open": "open_app", "close": "close_app", "switch": "switch_to_app"}[action]
    return Intent(tool, {"name": app}, lang, _r(action, lang, app=lambda l: _display(app, l)), app=app)


# --- matching -------------------------------------------------------------------

def _lang_of(tag: str, hint: str) -> str:
    if tag in ("en", "hi", "mr"):
        return tag
    if tag == "dev":
        return hint if hint in ("hi", "mr") else "hi"
    return hint if hint in config.LANGUAGES else config.DEFAULT_LANG  # "any"


def _devanagari_digits(s: str) -> str:
    return s.translate(str.maketrans("०१२३४५६७८९", "0123456789"))


def _rule_intent(name: str, tool: str, m: re.Match, lang: str) -> Optional[Intent]:
    if name in ("volume_up", "volume_down"):
        lvl = "up" if name.endswith("up") else "down"
        return Intent(tool, {"level": lvl}, lang, reply_fn=_level_reply("volume"))
    if name == "volume_to":
        return Intent(tool, {"level": m.group(1)}, lang, reply_fn=_level_reply("volume"))
    if name in ("mute", "unmute"):
        return Intent(tool, {"level": name}, lang, _r(name, lang))
    if name in ("brightness_up", "brightness_down"):
        return Intent(tool, {"level": "up" if name.endswith("up") else "down"}, lang,
                      reply_fn=_level_reply("brightness"))
    if name == "brightness_to":
        return Intent(tool, {"level": m.group(1)}, lang, reply_fn=_level_reply("brightness"))
    if name in ("next", "previous"):
        return Intent(tool, {"action": name}, lang, _r(name, lang))
    if name in ("pause", "play"):
        return Intent(tool, {"action": name}, lang, "")  # the music itself is the answer
    if name == "youtube":
        q = m.group(1).strip()
        return Intent(tool, {"query": q}, lang, _r("youtube", lang, q=q))
    if name == "screenshot":
        return Intent(tool, {}, lang, _r("screenshot", lang))
    if name == "lock":
        return Intent(tool, {}, lang, _r("lock", lang))
    if name == "time":
        return Intent(tool, {}, lang, reply_fn=_time_reply)
    if name == "battery":
        return Intent(tool, {}, lang, reply_fn=_battery_reply)
    if name == "show_desktop":
        return Intent(tool, {"action": "minimize_all"}, lang, _r("desktop", lang))
    if name == "window":
        g = [x for x in m.groups() if x]
        action_word = next((x for x in g if _nfc(x.lower()) in _WINDOW_WORDS), None)
        if action_word is None:
            return None
        action = _WINDOW_WORDS[_nfc(action_word.lower())]
        target = next((x for x in g if x is not action_word), "")
        target = " ".join(w for w in target.split() if w.lower() not in ("this", "the", "that", "current", "window"))
        app = apps.find_app(target) if target else ""
        if target and not app:
            return None  # "minimize the thing" -> let the brain decide
        args = {"action": action, **({"app": app} if app else {})}
        return Intent(tool, args, lang, _r("window", lang), app=app or "")
    return None


_WINDOW_WORDS = {
    "minimize": "minimize", "minimise": "minimize", "maximize": "maximize", "maximise": "maximize",
    "restore": "restore", "left": "snap_left", "right": "snap_right",
    "छोटी": "minimize", "छोटा": "minimize", "मिनिमाइज़": "minimize", "मिनिमाइज": "minimize", "लहान": "minimize",
    "मिनिमाइझ": "minimize", "बड़ी": "maximize", "बड़ा": "maximize", "मैक्सिमाइज़": "maximize",
    "मैक्सिमाइज": "maximize", "मोठी": "maximize", "मोठं": "maximize", "मॅक्सिमाइझ": "maximize",
}
_WINDOW_WORDS = {_nfc(k): v for k, v in _WINDOW_WORDS.items()}


def match(text: str, lang_hint: str = "en") -> Optional[Intent]:
    text = _devanagari_digits(_nfc(text)).strip().rstrip(".!?।").strip()
    if not text:
        return None
    from desktop import intents as desktop_intents
    it = desktop_intents.match(text, lang_hint)  # "change your voice to Hindi", "speak slower"...
    if it:
        return it
    from skills import intents as skill_intents
    it = skill_intents.match(text, lang_hint)  # "show my skills", "do it differently next time"
    if it:
        return it
    from ai_manager import intents as ai_intents
    it = ai_intents.match(text, lang_hint)  # "ask Claude ..." (any length)
    if it:
        return it
    from memory import intents as memory_intents
    if len(tokens(text)) <= 20:
        it = memory_intents.match(text, lang_hint)  # reminders, to-dos, briefing, remember...
        if it:
            return it
    if len(tokens(text)) > 9:
        return None  # long sentences are real requests for the brain
    low = text.lower()
    for name, tool, patterns in RULES:
        for tag, rx in patterns:
            m = rx.search(low)
            if m:
                it = _rule_intent(name, tool, m, _lang_of(tag, lang_hint))
                if it:
                    return it
    return _app_intent(text, lang_hint)
