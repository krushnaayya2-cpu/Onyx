"""Settings by voice: "change your voice to Hindi", "मराठीत बोल", "use a male voice",
"speak slower", "start with Windows", "open your settings"."""
from __future__ import annotations

import re
import unicodedata

_L = r"(english|hindi|marathi|अंग्रेज़ी|अंग्रेजी|इंग्लिश|हिंदी|हिन्दी|मराठी|इंग्रजी)"


def _rx(p):
    return re.compile(unicodedata.normalize("NFC", p), re.IGNORECASE)


LANG = [
    _rx(r"\b(?:change|switch|set) (?:your )?(?:voice|language) to " + _L + r"\b"),
    _rx(r"\b(?:always )?(?:speak|talk|reply|answer|respond) (?:to me )?(?:only )?in " + _L + r"\b"),
    _rx(_L + r"\s+(?:में|मे)\s+(?:ही\s+)?(?:बोलो|बात करो|जवाब दो|बोलिए)"),
    _rx(r"(हिंदीत|मराठीत|इंग्रजीत)\s+(?:च\s+)?(?:बोल|बोला|उत्तर दे)"),
]
AUTO = [_rx(r"\b(?:reply|speak|answer|talk) in (?:my|the same|whatever) language\b|\bmatch my language\b"),
        _rx(r"मेरी भाषा में (?:बोलो|जवाब दो)|जिस भाषा में मैं बोलूँ"),
        _rx(r"माझ्या भाषेत (?:बोल|उत्तर दे)")]
VOICE = [(r, g) for g, rs in {
    "male": [r"\b(?:use|switch to|change to|give me) (?:a |the )?(?:male|man'?s|boy'?s) voice\b",
             r"(?:आदमी|पुरुष|लड़के|मर्द) की आवाज़? (?:में|लगाओ|करो)", r"(?:पुरुषाचा|पुरुषी) आवाज"],
    "female": [r"\b(?:use|switch to|change to|give me) (?:a |the )?(?:female|woman'?s|girl'?s) voice\b",
               r"(?:औरत|महिला|लड़की) की आवाज़? (?:में|लगाओ|करो)", r"(?:स्त्रीचा|बाईचा) आवाज"],
}.items() for r in [_rx(x) for x in rs]]
SPEED = [(_rx(r"\b(?:speak|talk) (?:a bit |a little )?(faster|quicker|slower|more slowly)\b"), None),
         (_rx(r"(?:थोड़ा\s+)?(जल्दी|तेज़|तेज|धीरे) (?:बोलो|बोलिए)"), None),
         (_rx(r"(?:थोडं\s+)?(जलद|पटपट|हळू) बोल"), None)]
AUTOSTART = [(_rx(r"\b(?:start|launch|open|run) (?:yourself )?(?:automatically )?(?:with|when) (?:windows|my pc|the pc)"
                  r"(?: starts| boots)?\b"), True),
             (_rx(r"\b(?:don'?t|do not|stop) (?:start|starting|launching) (?:with|when) windows\b"), False),
             (_rx(r"विंडोज़? के साथ (?:शुरू|चालू) हो"), True), (_rx(r"विंडोजसोबत सुरू हो"), True)]
SETTINGS = [_rx(r"\b(?:open|show) (?:your|onyx'?s?|the onyx) settings\b"),
            _rx(r"(?:अपनी|तुम्हारी|ओनिक्स की) सेटिंग्स? (?:खोलो|दिखाओ)"), _rx(r"(?:तुझ्या|ओनिक्सच्या) सेटिंग्ज (?:उघड|दाखव)")]

R_LANG = {"en": "Okay, I'll speak English from now on.", "hi": "ठीक है, अब से मैं हिंदी में बोलूँगी।",
          "mr": "ठीक आहे, आता मी मराठीत बोलेन."}
R_AUTO = {"en": "Okay, I'll reply in whatever language you speak.",
          "hi": "ठीक है, आप जिस भाषा में बोलेंगे, मैं उसी में जवाब दूँगी।",
          "mr": "ठीक आहे, तुम्ही ज्या भाषेत बोलाल, त्याच भाषेत उत्तर देईन."}
R_VOICE = {"en": "Okay, this is my new voice.", "hi": "ठीक है, यह मेरी नई आवाज़ है।", "mr": "ठीक आहे, हा माझा नवा आवाज आहे."}
R_SPEED = {"en": "Okay, is this better?", "hi": "ठीक है, अब कैसा है?", "mr": "ठीक आहे, आता कसं वाटतं?"}
R_AUTO_ON = {"en": "Done, I'll start with Windows.", "hi": "हो गया, मैं विंडोज़ के साथ शुरू हो जाऊँगी।",
             "mr": "झालं, मी विंडोजसोबत सुरू होईन."}
R_AUTO_OFF = {"en": "Okay, I won't start with Windows any more.", "hi": "ठीक है, अब मैं विंडोज़ के साथ शुरू नहीं होऊँगी।",
              "mr": "ठीक आहे, आता मी विंडोजसोबत सुरू होणार नाही."}
R_SETTINGS = {"en": "Here are my settings.", "hi": "यह रहीं मेरी सेटिंग्स।", "mr": "या माझ्या सेटिंग्ज."}

_FASTER = {"faster", "quicker", "जल्दी", "तेज़", "तेज", "जलद", "पटपट"}


def _lang_of(text: str, hint: str) -> str:
    from voice.language import detect
    return detect(text, hint)


def _t(table):
    from intents import localized
    return lambda lang: localized(table, lang)


def match(text: str, hint: str):
    from intents import Intent
    from tools.preferences import lang_code
    t = unicodedata.normalize("NFC", text).strip().rstrip(".!?।").strip()
    for rx in AUTO:
        if rx.search(t):
            lang = _lang_of(t, hint)
            return Intent("set_reply_language", {"language": "auto"}, lang, _t(R_AUTO)(lang))
    for rx in LANG:
        m = rx.search(t)
        if m:
            word = m.group(1)
            code = lang_code(word) or {"हिंदीत": "hi", "मराठीत": "mr", "इंग्रजीत": "en"}.get(word)
            if code:
                # Confirm in the new language, in the new voice.
                return Intent("set_reply_language", {"language": code}, code, _t(R_LANG)(code))
    for rx, gender in VOICE:
        if rx.search(t):
            lang = _lang_of(t, hint)
            return Intent("set_voice", {"voice": gender}, lang, _t(R_VOICE)(lang))
    for rx, _ in SPEED:
        m = rx.search(t)
        if m:
            lang = _lang_of(t, hint)
            change = "faster" if m.group(1).lower() in _FASTER else "slower"
            return Intent("set_speech_rate", {"change": change}, lang, _t(R_SPEED)(lang))
    for rx, on in AUTOSTART:
        if rx.search(t):
            lang = _lang_of(t, hint)
            return Intent("start_with_windows", {"enabled": on}, lang, _t(R_AUTO_ON if on else R_AUTO_OFF)(lang))
    for rx in SETTINGS:
        if rx.search(t):
            lang = _lang_of(t, hint)
            return Intent("open_settings", {}, lang, _t(R_SETTINGS)(lang))
    return None
