"""Understanding when, in English, Hindi, Marathi and Hinglish.

    parse("kal subah 7 vajta uthav", now)       -> tomorrow 07:00
    parse("remind me in 10 minutes to call mom") -> now + 10 min, rest "call mom"
    parse("शाम साढ़े 6 बजे दवाई लेना याद दिलाना")    -> today 18:30
    parse("दर सोमवारी सकाळी 9 वाजता मीटिंग")        -> next Monday 09:00, weekly

No date library: none of them understand "परवा दुपारी" or "साढ़े सात".
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass
from typing import Optional

_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

NUMBER_WORDS = {
    # English
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
    "a": 1, "an": 1,
    # Hindi
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "छे": 6, "सात": 7, "आठ": 8,
    "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12, "पंद्रह": 15, "बीस": 20, "तीस": 30, "चालीस": 40,
    # Marathi
    "दोन": 2, "पाच": 5, "सहा": 6, "नऊ": 9, "दहा": 10, "अकरा": 11, "बारा": 12, "पंधरा": 15, "वीस": 20, "चाळीस": 40,
    # Hinglish / Latin Marathi
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "che": 6,
    "saat": 7, "sat": 7, "aath": 8, "ath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12,
    "don": 2, "tin": 3, "paach": 5, "saha": 6, "nav": 9, "daha": 10, "akra": 11, "bara": 12,
}
_NUM = r"(\d{1,2}|" + "|".join(sorted((re.escape(w) for w in NUMBER_WORDS if len(w) > 1), key=len, reverse=True)) + ")"

# "half past" style words: Hindi साढ़े/सवा/पौने, Marathi साडे/सव्वा/पावणे, and fixed ones.
_FRACTION = {"साढ़े": 30, "साढे": 30, "साडे": 30, "sadhe": 30, "saadhe": 30, "sade": 30,
             "सवा": 15, "सव्वा": 15, "sava": 15, "savva": 15,
             "पौने": -15, "पावणे": -15, "paune": -15, "pavne": -15}
_FIXED = {"डेढ़": (1, 30), "डेढ": (1, 30), "दीड": (1, 30), "dedh": (1, 30), "deed": (1, 30),
          "ढाई": (2, 30), "अडीच": (2, 30), "dhai": (2, 30), "adich": (2, 30)}

_CLOCK_MARK = r"(?:o'?\s?clock|baje|bajey|बजे|बजकर|वाजता|वाजले|वाजत|vajta|vajata|wajta|वा\.)"
_AMPM = r"(a\.?\s?m\.?|p\.?\s?m\.?)"

DAYPARTS = [
    # (pattern, kind)
    (r"\b(?:early )?morning\b|सुबह|सवेरे|सकाळी|सकाळ|subah|subha|savere|sakali|sakaali", "morning"),
    (r"\bafternoon\b|दोपहर|दुपारी|दुपार|dopahar|dupari|dupaari", "afternoon"),
    (r"\bevening\b|शाम|संध्याकाळी|सायंकाळी|संध्याकाळ|sham|shaam|sandhyakali|sandhyakaali", "evening"),
    (r"\btonight\b|\bnight\b|रात|रात्री|raat|ratri|raatri", "night"),
]
DAYPART_DEFAULT = {"morning": (8, 0), "afternoon": (14, 0), "evening": (18, 0), "night": (21, 0)}

WEEKDAYS = {
    0: r"monday|mon\b|सोमवार|somvar|somwar",
    1: r"tuesday|tue\b|मंगलवार|मंगळवार|mangalvar|mangalwar|mangalwaar",
    2: r"wednesday|wed\b|बुधवार|budhvar|budhwar",
    3: r"thursday|thu\b|thurs\b|गुरुवार|बृहस्पतिवार|guruvar|guruwar",
    4: r"friday|fri\b|शुक्रवार|shukravar|shukrawar",
    5: r"saturday|sat\b(?!\s*(?:baje|बजे|वाजता|vajta))|शनिवार|shanivar|shaniwar",
    6: r"sunday|sun\b|रविवार|ravivar|raviwar|इतवार",
}
MONTHS = {
    1: r"january|jan|जनवरी|जानेवारी", 2: r"february|feb|फ़रवरी|फरवरी|फेब्रुवारी", 3: r"march|mar|मार्च",
    4: r"april|apr|अप्रैल|एप्रिल", 5: r"may|मई|मे", 6: r"june|jun|जून", 7: r"july|jul|जुलाई|जुलै",
    8: r"august|aug|अगस्त|ऑगस्ट", 9: r"september|sept|sep|सितंबर|सप्टेंबर",
    10: r"october|oct|अक्टूबर|ऑक्टोबर", 11: r"november|nov|नवंबर|नोव्हेंबर",
    12: r"december|dec|दिसंबर|डिसेंबर",
}

_DAY_WORDS = [
    (r"\bday after tomorrow\b|परसों|परवा|parso|parson|parsoon|parva|parwa", 2),
    (r"\btomorrow\b|\btmrw\b|कल|उद्या|\bkal\b|\budya\b|\budyaa\b", 1),
    (r"\btoday\b|\btonight\b|आज|\baaj\b|\baj\b", 0),
]
_UNITS = [
    (r"seconds?|secs?|सेकंड|सेकंदांनी|सेकंदात", "seconds"),
    (r"minutes?|mins?|मिनट|मिनिट(?:ांनी|ानी|ानंतर|ात|ांत)?|minute|minat", "minutes"),
    (r"hours?|hrs?|घंटे|घंटा|तास(?:ांनी|ाने|ानंतर|ात)?|ghante|ghanta|ghante", "hours"),
    (r"days?|दिन|दिवस(?:ांनी|ानंतर)?|din", "days"),
]
_UNIT_RX = "(" + "|".join(p for p, _ in _UNITS) + ")"


@dataclass
class When:
    at: Optional[dt.datetime]  # None if no time was found
    recur: Optional[str] = None  # None | "daily" | "weekdays" | "weekly:0".."weekly:6"
    rest: str = ""  # the text with the time words taken out
    explicit_time: bool = False  # a clock time was given (not just "tomorrow")


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text).translate(_DIGITS).lower()


def _num(word: str) -> Optional[int]:
    w = word.strip().lower()
    if w.isdigit():
        return int(w)
    return NUMBER_WORDS.get(w)


def _blank(text: str, span: tuple[int, int]) -> str:
    """Replace a matched span with spaces (keeps other spans' positions valid)."""
    a, b = span
    return text[:a] + " " * (b - a) + text[b:]


def _rx(p: str) -> re.Pattern:
    return re.compile(unicodedata.normalize("NFC", p), re.IGNORECASE)


_REL = [
    _rx(r"\b(?:in|after|within)\s+(?:about\s+)?(half an?|an?|" + _NUM[1:-1] + r")\s*" + _UNIT_RX + r"\b"),
    _rx(r"(?:आधे|आधा|अर्ध्या|aadhe|adhe|ardhya)\s*(घंटे|घंटा|तासाने|तासात|तासांनी|ghante)\s*(?:में|बाद|me|mein|baad)?"),
    _rx(_NUM + r"\s*" + _UNIT_RX + r"\s*(?:में|के बाद|बाद|mein|me|baad|ke baad|नंतर|ने|मध्ये)"),
    _rx(_NUM + r"\s*(मिनिटांनी|मिनिटानी|मिनिटानंतर|मिनिटात|तासांनी|तासाने|तासानंतर|दिवसांनी|दिवसानंतर|सेकंदांनी)"),
]


def _relative(t: str, now: dt.datetime) -> Optional[tuple[dt.datetime, tuple[int, int]]]:
    for i, rx in enumerate(_REL):
        m = rx.search(t)
        if not m:
            continue
        if i == 1:  # half an hour
            return now + dt.timedelta(minutes=30), m.span()
        qty, unit_word = m.group(1), m.group(2)
        if qty.startswith("half"):
            n = 0.5
        else:
            n = _num(qty)
            if n is None:
                continue
        unit = next(u for p, u in _UNITS if re.fullmatch(p, unit_word, re.IGNORECASE)
                    or re.match(p, unit_word, re.IGNORECASE))
        return now + dt.timedelta(**{unit: n}), m.span()
    return None


def _recurrence(t: str) -> tuple[Optional[str], Optional[tuple[int, int]]]:
    m = _rx(r"\bevery ?day\b|\bdaily\b|\beach day\b|हर रोज़?|रोज़ाना|रोजाना|रोज़|रोज|दररोज|रोज़|\broz\b|\brozana\b|"
            r"\bdarroj\b|हर दिन").search(t)
    if m:
        return "daily", m.span()
    m = _rx(r"\b(?:every )?weekdays?\b|सोमवार से शुक्रवार|सोमवार ते शुक्रवार").search(t)
    if m:
        return "weekdays", m.span()
    for d, p in WEEKDAYS.items():
        m = _rx(r"(?:\bevery\s+|\beach\s+|हर\s+|दर\s+|har\s+|dar\s+)(?:" + p + r")(?:ी|ला|को)?").search(t)
        if m:
            return f"weekly:{d}", m.span()
    return None, None


def _day(t: str, now: dt.datetime) -> tuple[Optional[dt.date], Optional[tuple[int, int]]]:
    for p, offset in _DAY_WORDS:
        m = _rx(p).search(t)
        if m:
            return (now + dt.timedelta(days=offset)).date(), m.span()
    for d, p in WEEKDAYS.items():
        m = _rx(r"(?:\b(?:next|this|on|coming)\s+)?(?:" + p + r")(?:ी|ला|को|च्या)?").search(t)
        if m:
            ahead = (d - now.weekday()) % 7 or 7
            if "this" in m.group(0) and d == now.weekday():
                ahead = 0
            return (now + dt.timedelta(days=ahead)).date(), m.span()
    for mo, p in MONTHS.items():
        m = _rx(r"(?:\bon\s+)?(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\s*(?:of\s+)?(?:" + p + r")\b").search(t) \
            or _rx(r"(?:\bon\s+)?\b(?:" + p + r")\s+(\d{1,2})(?:st|nd|rd|th)?\b").search(t)
        if m:
            day = int(m.group(1))
            try:
                date = dt.date(now.year, mo, day)
            except ValueError:
                continue
            if date < now.date():
                date = date.replace(year=now.year + 1)
            return date, m.span()
    return None, None


def _daypart(t: str) -> tuple[Optional[str], Optional[tuple[int, int]]]:
    for p, kind in DAYPARTS:
        m = _rx(p).search(t)
        if m:
            return kind, m.span()
    return None, None


def _clock(t: str) -> Optional[tuple[int, int, Optional[str], tuple[int, int], bool]]:
    """(hour, minute, am/pm, span, strong). strong = clearly a time (h:mm, am/pm, बजे)."""
    # Fixed words: डेढ़ / ढाई / दीड / अडीच (+ optional बजे)
    for w, (h, mi) in _FIXED.items():
        m = _rx(r"(?<![\w])" + re.escape(w) + r"\s*" + _CLOCK_MARK + r"?").search(t)
        if m:
            return h, mi, None, m.span(), True
    # साढ़े 7 / सवा आठ / पौने 9 / साडे सात
    frac = "|".join(re.escape(w) for w in _FRACTION)
    m = _rx(r"(" + frac + r")\s*" + _NUM + r"\s*" + _CLOCK_MARK + r"?").search(t)
    if m:
        h = _num(m.group(2))
        if h is not None and 1 <= h <= 12:
            off = _FRACTION[m.group(1).lower()]
            if off < 0:
                h, mi = (h - 1) or 12, 60 + off
            else:
                mi = off
            return h, mi, None, m.span(), True
    # 7:30 / 7.30 pm / at 7 / 7 am / 7 baje / सात बजे / 7 वाजता
    m = _rx(r"(?:\b(?:at|by|@)\s*)?(\d{1,2})[:.](\d{2})\s*" + _AMPM + r"?\s*" + _CLOCK_MARK + r"?").search(t)
    if m:
        return int(m.group(1)), int(m.group(2)), _ampm(m.group(3)), m.span(), True
    m = _rx(r"(?:\b(?:at|by|@)\s*)?" + _NUM + r"\s*" + _AMPM).search(t)
    if m and _num(m.group(1)) is not None:
        return _num(m.group(1)), 0, _ampm(m.group(2)), m.span(), True
    m = _rx(_NUM + r"\s*" + _CLOCK_MARK).search(t)
    if m and _num(m.group(1)) is not None:
        return _num(m.group(1)), 0, None, m.span(), True
    m = _rx(r"(?:\bat\s+)?(?:\bnoon\b|\bmidday\b)").search(t)
    if m:
        return 12, 0, "pm", m.span(), True
    m = _rx(r"(?:\bat\s+)?(?:\bmidnight\b|आधी रात|मध्यरात्री)").search(t)
    if m:
        return 12, 0, "am", m.span(), True
    m = _rx(r"\b(?:at|by)\s+(\d{1,2})\b(?!\s*" + _UNIT_RX + r")").search(t)
    if m:
        return int(m.group(1)), 0, None, m.span(), False
    return None


def _ampm(s: Optional[str]) -> Optional[str]:
    if not s:
        return None
    return "am" if s.lower().startswith("a") else "pm"


def _hour24(h: int, ampm: Optional[str], part: Optional[str]) -> Optional[int]:
    """12-hour clock + am/pm or day part -> 0..23 (None if still ambiguous)."""
    if h > 23:
        return None
    if h >= 13:
        return h
    if ampm == "am":
        return 0 if h == 12 else h
    if ampm == "pm":
        return 12 if h == 12 else h + 12
    if part == "morning":
        return 0 if h == 12 else h
    if part == "afternoon":
        return h if h in (11, 12) else h + 12
    if part == "evening":
        return h + 12 if h < 12 else 12
    if part == "night":
        if h == 12:
            return 0
        return h if h <= 4 else h + 12
    return None


def _ambiguous(h: int, mi: int, day: Optional[dt.date], now: dt.datetime, alarm: bool) -> dt.datetime:
    """'at 7' with no am/pm: the earliest sensible 7 o'clock still ahead.

    Alarms mean morning. Otherwise skip midnight-6 AM unless nothing else fits.
    """
    days = [day] if day else [now.date(), now.date() + dt.timedelta(days=1)]
    hours = [h % 12] if alarm else [h % 12, h % 12 + 12]
    cands = sorted(dt.datetime.combine(d, dt.time(hh, mi)) for d in days for hh in hours)
    future = [c for c in cands if c > now]
    sensible = [c for c in future if alarm or c.hour >= 6]
    if sensible:
        return sensible[0]
    if future:
        return future[0]
    return cands[0] + dt.timedelta(days=1)


def parse(text: str, now: Optional[dt.datetime] = None, alarm: Optional[bool] = None) -> When:
    """alarm: treat bare hours as morning (default: guessed from the words)."""
    now = (now or dt.datetime.now()).replace(microsecond=0)
    if alarm is None:
        alarm = is_alarm(text)
    reminder = is_reminder_request(text)
    t = _norm(text)
    work = t

    rel = _relative(work, now)
    if rel:
        at, span = rel
        work = _blank(work, span)
        return When(at, None, _clean_rest(text, work), True)

    recur, rspan = _recurrence(work)
    if rspan:
        work = _blank(work, rspan)
    day, dspan = (None, None)
    if not recur or recur in ("daily", "weekdays"):
        day, dspan = _day(work, now)
        if dspan:
            work = _blank(work, dspan)
    part, pspan = _daypart(work)
    if pspan:
        work = _blank(work, pspan)
    clock = _clock(work)
    if clock and not clock[4] and not (part or day or recur or reminder or alarm):
        clock = None  # "at 3" alone is too weak ("meet at 3 gates"), unless it's clearly a reminder
    if clock:
        work = _blank(work, clock[3])

    if not (clock or part or day or recur):
        return When(None, None, text.strip(), False)

    if recur and recur.startswith("weekly:"):
        wd = int(recur.split(":")[1])
        day = (now + dt.timedelta(days=(wd - now.weekday()) % 7)).date()

    # Time of day
    explicit = clock is not None
    if clock:
        h, mi, ampm, _, _ = clock
        if mi > 59:
            return When(None, None, text.strip(), False)
        h24 = _hour24(h, ampm, part)
    elif part:
        h24, mi = DAYPART_DEFAULT[part]
    else:
        h24, mi = DAYPART_DEFAULT["morning"]  # "tomorrow" alone -> 8 AM

    base_day = day or now.date()
    if h24 is None:
        at = _ambiguous(h, mi, day, now, alarm)
        if recur == "weekdays":
            while at.weekday() >= 5:
                at += dt.timedelta(days=1)
        return When(at, recur, _clean_rest(text, work), explicit)

    at = dt.datetime.combine(base_day, dt.time(h24, mi))
    if at <= now:
        if day is not None and day != now.date():
            pass  # an explicit date in the past (rare): keep it, caller decides
        elif recur == "weekdays" or recur == "daily" or recur is None or recur.startswith("weekly"):
            at += dt.timedelta(days=7 if recur and recur.startswith("weekly") else 1)
    if recur == "weekdays":
        while at.weekday() >= 5:
            at += dt.timedelta(days=1)
    return When(at, recur, _clean_rest(text, work), explicit)


def next_occurrence(at: dt.datetime, recur: Optional[str], after: dt.datetime) -> Optional[dt.datetime]:
    """The next time a repeating reminder is due, strictly after `after`."""
    if not recur:
        return None
    step = dt.timedelta(days=7 if recur.startswith("weekly") else 1)
    nxt = at
    while nxt <= after:
        nxt += step
    if recur == "weekdays":
        while nxt.weekday() >= 5:
            nxt += dt.timedelta(days=1)
    return nxt


# --- what the reminder is about -------------------------------------------------

_TRIGGERS = _rx(
    r"\b(?:please\s+)?(?:set\s+(?:an?\s+)?(?:reminder|alarm)(?:\s+(?:for|to))?|remind me(?:\s+(?:to|that|about))?|"
    r"wake me(?:\s+up)?|alarm(?:\s+(?:for|at))?|reminder(?:\s+(?:for|to))?)\b|"
    r"याद (?:दिलाना|दिला देना|दिलाइए|दिला दो|दिलाओ|करवाना)|(?:मुझे\s+)?(?:उठा देना|उठाना|उठा दो|जगा देना|जगाना|जगा दो)|"
    r"अलार्म (?:लगा दो|लगाओ|लगा|सेट करो|लाव|लावा|सेट कर)|अलार्म|रिमाइंडर (?:लगा दो|सेट करो|लाव)?|"
    r"आठवण (?:करून दे|करून द्या|करून देशील का|कर)|(?:मला\s+)?(?:उठव|उठवा|उठवशील का)|"
    r"\byaad (?:dilana|dila dena|dila do)\b|\b(?:utha dena|uthana|jaga dena)\b|\b(?:uthav|uthva)\b|"
    r"\b(?:aathvan|athvan) (?:karun de|kar)\b|\breminder (?:laga do|set karo)\b"
)
_EDGE_START = _rx(r"^(?:(?:to|that|about|for|ki|ke|की|कि|के लिए|का|ला|ची|चे|च्या|बद्दल|मुझे|मला|me|mala|mujhe|please|"
                  r"onyx|ओनिक्स|ok|and|और|आणि)(?:\s+|$))+")
# Only whole trailing words: "दवाई लेना" must keep its "ना".
_EDGE_END = _rx(r"(?:\s+(?:है|हैं|आहे|करना|करने|के लिए|na|ना|please|को|ला|hai|aahe))+$")


def _clean_rest(original: str, worked: str) -> str:
    """Original-cased text minus the blanked time words and the trigger phrase."""
    norm = _norm(original)
    if len(norm) != len(worked):  # NFC/lowercasing changed length: fall back to the worked text
        out = worked
    else:
        out = "".join(o if w != " " or n == " " else " " for o, n, w in
                      zip(unicodedata.normalize("NFC", original), norm, worked))
    out = _TRIGGERS.sub(" ", out)
    out = re.sub(r"\s+", " ", out).strip(" ,.।!?-")
    prev = None
    while prev != out:
        prev = out
        out = _EDGE_END.sub("", _EDGE_START.sub("", out)).strip(" ,.।!?-")
    return out


def is_alarm(text: str) -> bool:
    return bool(_rx(r"\b(?:alarm|wake me)\b|अलार्म|उठा|उठव|जगा|\buth[a-z]*\b|\bjaga").search(_norm(text)))


def is_reminder_request(text: str) -> bool:
    return bool(_TRIGGERS.search(_norm(text)))
