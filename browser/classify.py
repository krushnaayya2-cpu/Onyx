"""What would an action on a page do? Used by the safety rules.

pay      buttons that pay / buy / place an order        -> blocked: the user does it
captcha  CAPTCHAs ("I'm not a robot", reCAPTCHA iframes)  -> blocked: the user does it
credentials  password / OTP / PIN / card fields          -> blocked: the user types them
submit / send / post / delete   form submissions etc.    -> asks first, with what's filled
exam     graded or proctored tests                        -> blocked: offer study help
open     ordinary links and buttons                       -> allowed (and logged)
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from safety.sensitive import is_secret_field


def _rx(p: str) -> re.Pattern:
    return re.compile(unicodedata.normalize("NFC", p), re.IGNORECASE)


PAY = _rx(r"\b(?:pay(?:\s+now)?|make (?:a )?payment|proceed to (?:pay|payment|checkout)|checkout|check out|"
          r"buy(?: it)? now|buy|purchase|place (?:your )?order|confirm (?:order|payment|purchase)|complete purchase|"
          r"add (?:a )?(?:card|upi)|subscribe now|upgrade now|donate|transfer)\b|"
          r"भुगतान|पेमेंट करें|अभी खरीदें|खरीदें|ऑर्डर करें|ऑर्डर दें|खरेदी करा|पैसे भरा|पेमेंट करा")
POST = _rx(r"\b(?:post|publish|tweet|share|comment|reply|send message|retweet)\b|पोस्ट करें|शेयर करें|पोस्ट करा")
SEND = _rx(r"\b(?:send|send now|email it|forward)\b|भेजें|पाठवा")
DELETE = _rx(r"\b(?:delete|remove|deactivate|close account|unsubscribe|cancel (?:my )?(?:order|subscription|booking))\b|"
             r"हटाएं|डिलीट|काढून टाका")
SUBMIT = _rx(r"\b(?:submit|apply|apply now|register|sign up|create account|book(?: now)?|reserve|confirm|save|"
             r"update|continue|next|finish|done|send application|request)\b|जमा करें|सबमिट|अर्ज करा|नोंदणी")
CAPTCHA_FRAMES = _rx(r"recaptcha|hcaptcha|challenges\.cloudflare|turnstile|funcaptcha|arkoselabs|captcha")
CAPTCHA_TEXT = _rx(r"i'?m not a robot|verify (?:that )?you are (?:a )?human|captcha|कैप्चा|कॅप्चा")
OTP_FIELD = _rx(r"\botp\b|one.?time|verification code|security code|\bpin\b|cvv|cvc|card.?number|expiry|"
                r"ओटीपी|पिन|कार्ड")

# Graded / proctored tests: need a question counter or marks AND test words.
EXAM_WORDS = _rx(r"\b(?:exam|examination|quiz|assessment|proctor(?:ed|ing)?|online test|mock test|test series|"
                 r"graded|answer sheet)\b|परीक्षा|प्रश्नपत्र|टेस्ट")
EXAM_SIGNS = _rx(r"\bquestion\s+\d+\s*(?:of|/)\s*\d+|\b\d+\s*(?:marks?|points?)\b|time (?:left|remaining)|"
                 r"\bsubmit (?:test|exam|quiz|answers)\b|\bend (?:test|exam)\b|proctor|प्रश्न\s*\d+|गुण")


def is_exam(page: Optional[dict]) -> bool:
    if not page:
        return False
    blob = " ".join([page.get("title", ""), page.get("url", ""), " ".join(page.get("headings", [])),
                     page.get("text", "")[:3000]])
    return bool(EXAM_WORDS.search(blob)) and len(EXAM_SIGNS.findall(blob)) >= 2


def has_captcha(page: Optional[dict]) -> bool:
    if not page:
        return False
    if any(CAPTCHA_FRAMES.search(src or "") for src in page.get("iframes", [])):
        return True
    return any(CAPTCHA_TEXT.search(e.get("name", "")) for e in page.get("elements", []))


def element(page: Optional[dict], ref) -> Optional[dict]:
    if not page:
        return None
    try:
        r = int(ref)
    except (TypeError, ValueError):
        return None
    return next((e for e in page.get("elements", []) if e["ref"] == r), None)


def is_secret(el: Optional[dict]) -> bool:
    if not el:
        return False
    if el.get("secret") or el.get("type") == "password":
        return True
    ac = el.get("autocomplete", "")
    if ac in ("current-password", "new-password", "one-time-code", "cc-number", "cc-csc", "cc-exp"):
        return True
    label = f"{el.get('name', '')} {el.get('field', '')}"
    return is_secret_field(label) or bool(OTP_FIELD.search(label))


def click_category(page: Optional[dict], ref) -> str:
    """Safety category of clicking element `ref`."""
    if is_exam(page):
        return "exam"
    el = element(page, ref)
    if el is None:
        return "open"  # unknown target: the click itself will fail; nothing risky happens
    name = el.get("name", "")
    if CAPTCHA_TEXT.search(name):
        return "captcha"
    if PAY.search(name):
        return "pay"
    if el.get("role") in ("link",) and not el.get("submits"):
        return "open"
    if POST.search(name):
        return "post"
    if DELETE.search(name):
        return "delete"
    if SEND.search(name):
        return "send"
    if el.get("submits") or (el.get("form", -1) >= 0 and el.get("role") == "button" and SUBMIT.search(name)):
        return "submit"
    return "open"


def type_category(page: Optional[dict], ref) -> str:
    if is_exam(page):
        return "exam"
    return "credentials" if is_secret(element(page, ref)) else "open"
