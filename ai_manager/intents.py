"""'Ask Claude ...', 'जेमिनी से पूछो ...', 'ChatGPTला विचार ...' -> ask_ai with that model."""
from __future__ import annotations

import re
import unicodedata

_M = r"(claude|chat ?gpt|gpt|openai|gemini(?: pro)?|क्लॉड|क्लाउड|चैट ?जीपीटी|चॅट ?जीपीटी|जेमिनी(?: प्रो)?)"


def _rx(p):
    return re.compile(unicodedata.normalize("NFC", p), re.IGNORECASE)


PATTERNS = [
    ("en", _rx(r"^(?:please\s+)?(?:ask|tell|use)\s+" + _M + r"[,:]?\s+(?:to\s+|about\s+|whether\s+)?(.+)$"), 1, 2),
    ("hi", _rx(r"^" + _M + r"\s+से\s+(?:पूछो|पूछिए|पूछ)[,:]?\s+(.+)$"), 1, 2),
    ("hi", _rx(r"^(.+?)\s+" + _M + r"\s+से\s+(?:पूछो|पूछिए|पूछ)$"), 2, 1),
    ("hi", _rx(r"^" + _M + r"\s+se\s+(?:poocho|puchho|pucho)[,:]?\s+(.+)$"), 1, 2),
    ("mr", _rx(r"^" + _M + r"ला\s+(?:विचार|विचारा)[,:]?\s+(.+)$"), 1, 2),
    ("mr", _rx(r"^(.+?)\s+" + _M + r"ला\s+(?:विचार|विचारा)$"), 2, 1),
]


def match(text: str, hint: str):
    from intents import Intent
    from tools.ai import spoken_reply
    t = unicodedata.normalize("NFC", text).strip().rstrip(".!?।").strip()
    for lang, rx, mi, ti in PATTERNS:
        m = rx.match(t)
        if m:
            from ai_manager.router import named_model
            model = named_model(m.group(mi)) or "auto"
            lang = lang if lang != "en" or not re.search(r"[ऀ-ॿ]", m.group(ti)) else hint
            return Intent("ask_ai", {"task": m.group(ti).strip(), "model": model}, lang, reply_fn=spoken_reply)
    return None
