"""Finding secrets in text: passwords, OTPs, card numbers, CVV, PINs, bank
details, Aadhaar, PAN. Onyx never types, stores, speaks or logs these.

Detection is conservative on numbers (checksums where they exist) so phone
numbers and dates are not flagged, and keyword-based for things that have no
fixed shape ("my password is hunter2", "OTP 482913", "ओटीपी 4829").
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


@dataclass
class Finding:
    kind: str  # "card number", "OTP", "password", ...
    start: int
    end: int


def _luhn(num: str) -> bool:
    total, alt = 0, False
    for ch in reversed(num):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


_VD = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
       [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
       [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
       [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_VP = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
       [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
       [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def _verhoeff(num: str) -> bool:
    """Aadhaar numbers carry a Verhoeff check digit."""
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _VD[c][_VP[i % 8][int(ch)]]
    return c == 0


# Numbers that are secret by shape.
_CARD = re.compile(r"(?<![\d])(?:\d[ -]?){12,18}\d(?![\d])")
_AADHAAR = re.compile(r"(?<![\d])[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?![\d])")
_PAN = re.compile(r"\b[A-Z]{3}[ABCFGHJLPT][A-Z]\d{4}[A-Z]\b")
_IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")

# Things that are secret because of the word before them. The value may be
# a word ("hunter2") or digits; "is / : / = / है / आहे / म्हणजे" may sit between.
_LINK = r"(?:\s*(?:is|was|:|=|-|है|हैं|आहे|म्हणजे|माझा|माझे|मेरा|मेरी|hai|aahe|ahe|number|no\.?|code)(?=[\s:=\d]))*"
_KEYWORDS = [
    ("password", r"(?:password|passcode|passwd|pwd|pass\s?word|पासवर्ड|पासवर्ड|पासवर्ड|पासकोड)"),
    ("OTP", r"(?:otp|o\.t\.p\.?|one[ -]time (?:password|code)|verification code|security code|ओटीपी|ओ\s?टी\s?पी)"),
    # "pin code 411001" is a postal code, not a secret.
    ("PIN", r"(?:upi pin|atm pin|m-?pin|\bpin(?!\s*code)|पिन(?!\s*कोड)|यूपीआई पिन)"),
    ("CVV", r"(?:cvv|cvc|card verification|सीवीवी)"),
    ("bank account number", r"(?:account (?:number|no\.?)|a/c(?: no\.?)?|bank account|खाता (?:संख्या|नंबर)|"
                            r"अकाउंट नंबर|खाते क्रमांक|बँक खाते)"),
    ("card number", r"(?:card (?:number|no\.?)|कार्ड नंबर|कार्ड क्रमांक)"),
]
_VALUE = {
    "password": r"(\S{4,})",
    "OTP": r"(\d[\d ]{2,9}\d)",
    "PIN": r"(\d{4,6})",
    "CVV": r"(\d{3,4})",
    "bank account number": r"(\d[\d ]{7,20}\d)",
    "card number": r"(\d[\d -]{10,22}\d)",
}
_KW = [(kind, re.compile(kw + _LINK + r"\s*" + _VALUE[kind], re.IGNORECASE)) for kind, kw in _KEYWORDS]
# Words that follow "password" in harmless sentences ("password manager", "is wrong").
_NOT_A_PASSWORD = {"manager", "reset", "change", "changed", "wrong", "incorrect", "expired", "field", "box",
                   "please", "for", "of", "to", "kya", "क्या", "बदलो", "बदला", "विसरलो", "भूल", "gaya", "page",
                   "strong", "weak", "policy", "protected", "hint", "required"}


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text).translate(_DIGITS)


def find(text: str) -> list[Finding]:
    """All secret-looking spans in text (positions refer to the NFC text)."""
    if not text:
        return []
    t = _norm(str(text))
    out: list[Finding] = []
    for m in _CARD.finditer(t):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            out.append(Finding("card number", m.start(), m.end()))
    for m in _AADHAAR.finditer(t):
        if _verhoeff(re.sub(r"\D", "", m.group(0))):
            out.append(Finding("Aadhaar number", m.start(), m.end()))
    for rx, kind in ((_PAN, "PAN"), (_IFSC, "bank IFSC code")):
        for m in rx.finditer(t):
            out.append(Finding(kind, m.start(), m.end()))
    for kind, rx in _KW:
        for m in rx.finditer(t):
            value = m.group(1)
            if kind == "password" and value.strip(".,!?").lower() in _NOT_A_PASSWORD:
                continue
            out.append(Finding(kind, m.start(1), m.end(1)))
    # Merge overlaps, keep the first kind found.
    out.sort(key=lambda f: (f.start, -f.end))
    merged: list[Finding] = []
    for f in out:
        if merged and f.start < merged[-1].end:
            merged[-1].end = max(merged[-1].end, f.end)
            continue
        merged.append(f)
    return merged


def contains(text) -> list[str]:
    """Kinds of secrets in text (or in any string inside a dict/list)."""
    kinds: list[str] = []
    for s in _strings(text):
        kinds += [f.kind for f in find(s)]
    return sorted(set(kinds))


def redact(text: str) -> str:
    """Replace secrets with [hidden card number] etc."""
    if not isinstance(text, str) or not text:
        return text
    t = _norm(text)
    findings = find(t)
    for f in reversed(findings):
        t = t[: f.start] + f"[hidden {f.kind}]" + t[f.end:]
    return t if findings else text


def redact_any(value):
    """redact() through dicts and lists (for logging tool args)."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: ("[hidden]" if is_secret_field(str(k)) else redact_any(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_any(v) for v in value]
    return value


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


_SECRET_FIELD = re.compile(
    r"pass(?:word|code|wd)?|pwd|otp|one.?time|verification.?code|security.?code|\bpin\b|mpin|upi|cvv|cvc|"
    r"card.?(?:number|no)|cc.?num|expir|account.?(?:number|no)|ifsc|aadhaa?r|\bpan\b|captcha|"
    r"पासवर्ड|ओटीपी|पिन|कार्ड|खाता|आधार",
    re.IGNORECASE,
)


def is_secret_field(name: str) -> bool:
    """Is a form field / argument name one Onyx must never fill? (used by the browser in Phase 5)"""
    return bool(_SECRET_FIELD.search(name or ""))
