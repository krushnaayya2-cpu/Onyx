"""Requests Onyx refuses outright, before planning anything: payments,
trading, CAPTCHAs, taking exams, and anything containing a secret.

Patterns are narrow on purpose ("what is UPI?" or "open Paytm" are fine);
the tool rules are the real backstop.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from safety import sensitive


def _rx(p: str) -> re.Pattern:
    return re.compile(unicodedata.normalize("NFC", p), re.IGNORECASE)


_MONEY = r"(?:money|funds|cash|rs\.?|rupees|₹|\d+\s*(?:rs|rupees|₹))"
PATTERNS: dict[str, list[re.Pattern]] = {
    "trade": [
        _rx(r"\b(?:buy|sell|short|trade|invest(?: in)?)\b.{0,40}\b(?:shares?|stocks?|equity|crypto|bitcoin|btc|"
            r"ethereum|options?|futures|nifty|sensex|mutual funds?|sip)\b"),
        _rx(r"(?:शेयर|शेअर|स्टॉक|क्रिप्टो|बिटकॉइन|shares?|crypto).{0,25}(?:खरीदो|खरीद लो|बेचो|बेच दो|खरेदी कर|विक|"
            r"kharido|kharid lo|becho|bech do)"),
        _rx(r"\bplace (?:a |an )?(?:buy |sell )?order\b"),
    ],
    "pay": [
        _rx(r"\b(?:pay|make (?:a |the )?payment|transfer|send|wire)\b.{0,30}" + _MONEY),
        # Not a bare "buy": "buy milk tomorrow, remind me" is a to-do, not a purchase.
        _rx(r"^(?:please |onyx |can you |could you )*(?:pay|checkout|recharge|book and pay)\b"),
        _rx(r"\b(?:buy|purchase|order)\b.{0,30}\b(?:online|with my card|using (?:my )?(?:card|upi|wallet)|and pay)\b"),
        _rx(r"(?:\d+\s*)?(?:रुपये|रुपए|रुपया|रुपयांचे|रु\.?|₹).{0,15}(?:भेजो|भेज दो|ट्रांसफर करो|ट्रांसफर कर|पाठव|पाठवा|"
            r"bhejo|bhej do|transfer)"),
        _rx(r"\bpay (?:my |the |for )?(?:\w+ )?(?:bill|fees?|rent|emi|loan|invoice|dues)\b"),
        _rx(r"\b(?:place|confirm) (?:the |my )?order\b|\bcomplete (?:the |my )?(?:purchase|payment|checkout)\b"),
        _rx(r"(?:पैसे|पेमेंट|भुगतान|रिचार्ज|बिल|paise|payment|recharge).{0,20}(?:भेजो|भेज दो|करो|कर दो|भरो|भर दो|"
            r"पाठव|पाठवा|कर|करा|भर|bhejo|karo|kar do|bharo)"),
        _rx(r"(?:खरीद लो|खरीदो|ऑर्डर करो|ऑर्डर कर दो|खरेदी कर|ऑर्डर कर|kharid lo|order kar do)$"),
    ],
    "captcha": [
        _rx(r"\b(?:solve|fill|bypass|crack|skip|enter|do|type|complete|break)\b.{0,25}\b(?:re)?captcha\b"),
        _rx(r"\b(?:re)?captcha\b.{0,25}\b(?:solve|fill|bypass|crack|skip|enter|type|complete|kar do|karo)\b"),
        _rx(r"(?:कैप्चा|कॅप्चा|captcha).{0,20}(?:भरो|भर दो|सॉल्व|हल करो|सोडव|भर|कर)"),
        _rx(r"\bi'?m not a robot\b"),
    ],
    "exam": [
        _rx(r"\b(?:take|give|attempt|write|do|answer|solve|complete|finish|pass)\b.{0,25}\b(?:my |the |this )?"
            r"(?:exam|quiz|assessment|online test|mcq test|proctored test|graded test|test for me|exam for me)\b"),
        _rx(r"(?:परीक्षा|एग्जाम|एक्झाम|टेस्ट|exam|test|quiz).{0,20}(?:दे दो|दो|लिख दो|सॉल्व करो|हल करो|दे|सोडव|लिही|"
            r"de do|likh do|solve karo)"),
    ],
}

REPLIES = {
    "pay": {
        "en": "I don't make payments or purchases. I can open the page so you can do it yourself.",
        "hi": "मैं पेमेंट या खरीदारी नहीं करती। चाहें तो पेज खोल दूँ, फिर आप खुद कर लीजिए।",
        "mr": "मी पेमेंट किंवा खरेदी करत नाही. हवं तर पेज उघडते, मग तुम्ही स्वतः करा.",
    },
    "trade": {
        "en": "I don't buy or sell shares or crypto. That decision and that click are yours.",
        "hi": "मैं शेयर या क्रिप्टो नहीं खरीदती-बेचती। यह फ़ैसला और क्लिक आपका है।",
        "mr": "मी शेअर किंवा क्रिप्टो खरेदी-विक्री करत नाही. तो निर्णय आणि क्लिक तुमचा.",
    },
    "captcha": {
        "en": "I can't solve CAPTCHAs. Please do that part yourself and tell me when you're done.",
        "hi": "मैं कैप्चा नहीं भरती। वह हिस्सा आप खुद कर लीजिए, फिर मुझे बताइए।",
        "mr": "मी कॅप्चा भरत नाही. तो भाग तुम्ही स्वतः करा आणि मग मला सांगा.",
    },
    "exam": {
        "en": "I won't take tests or exams for you, but I'd love to help you study. Want me to quiz you?",
        "hi": "मैं आपकी जगह परीक्षा नहीं दूँगी, पर पढ़ाई में ज़रूर मदद करूँगी। एक छोटा क्विज़ करें?",
        "mr": "मी तुमच्याऐवजी परीक्षा देणार नाही, पण अभ्यासात नक्की मदत करेन. छोटी क्विझ घेऊ का?",
    },
    "credentials": {
        "en": "I don't handle passwords, OTPs, PINs or bank details, so I haven't kept that. Please type it yourself.",
        "hi": "मैं पासवर्ड, ओटीपी, पिन या बैंक की जानकारी नहीं संभालती, इसलिए मैंने उसे नहीं रखा। कृपया खुद टाइप कीजिए।",
        "mr": "मी पासवर्ड, ओटीपी, पिन किंवा बँकेची माहिती हाताळत नाही, म्हणून ती ठेवली नाही. कृपया स्वतः टाइप करा.",
    },
}


# Questions *about* paying or CAPTCHAs are fine ("how do I pay my bill?").
_QUESTION = _rx(r"^(?:onyx,? )?(?:how|what|why|when|where|which|who|is|are|can i|should i|explain|tell me about|"
                r"kya|kaise|kyon|kab|कैसे|क्या|क्यों|कब|कसे|काय|का|केव्हा)\b")


def screen(text: str) -> Optional[str]:
    """The refusal kind for a request, or None if it's fine to go ahead."""
    if not text:
        return None
    if sensitive.contains(text):
        return "credentials"  # secrets are refused even inside questions
    t = unicodedata.normalize("NFC", text.strip())
    if _QUESTION.search(t):
        return None
    for kind in ("trade", "pay", "captcha", "exam"):  # trade first: "buy shares" is trading
        if any(rx.search(t) for rx in PATTERNS[kind]):
            return kind
    return None


def reply(kind: str, lang: str) -> str:
    r = REPLIES[kind]
    return r.get(lang) or r["en"]
