"""Instant handling of everyday memory commands (no model needed).

Reminders/alarms, "remember ...", to-dos, "my reminders", the daily briefing,
"forget that", and "I'm up" / "snooze" while an alarm rings.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from memory import reminders, speech, todos
from memory.timeparse import is_alarm, is_reminder_request, parse

_DEV = re.compile(r"[ऀ-ॿ]")
_MR_HINTS = re.compile(r"उद्या|परवा|सकाळी|दुपारी|संध्याकाळी|रात्री|वाजता|आठवण|उठव|यादी|माझ|आहे|लक्षात|विसर|"
                       r"झालं|टाक|सांग|दाखव|\budya\b|\bvajta\b|\bsakali\b|\buthav\b|\baathvan\b|\bparva\b")
_HI_LATIN = re.compile(r"\b(?:kal|baje|subah|yaad|dilana|uthana|karo|mein|hai|raat|sham|aaj)\b")


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def _rx(p: str) -> re.Pattern:
    return re.compile(_nfc(p), re.IGNORECASE)


def guess_lang(text: str, hint: str) -> str:
    if _MR_HINTS.search(text):
        return "mr"
    if _DEV.search(text):
        return hint if hint in ("hi", "mr") else "hi"
    if _HI_LATIN.search(text.lower()):
        return "hi"
    return "en"


def _r(d: dict, lang: str, **kw) -> str:
    from intents import localized
    return localized(d, lang, **kw)


# --- reply builders -----------------------------------------------------------------------

def _reminder_reply(data, lang):
    return data.get("spoken", "") if isinstance(data, dict) else ""


def _list_reminders_reply(data, lang):
    items = reminders.upcoming(5)
    if not items:
        return _r({"en": "You have no reminders.", "hi": "कोई रिमाइंडर नहीं है।", "mr": "कोणतीही आठवण नाही."}, lang)
    parts = []
    for r in items:
        when = speech.say_when(r.due_dt, lang)
        what = r.text or {"en": "alarm", "hi": "अलार्म", "mr": "अलार्म"}[lang]
        parts.append(f"{what}, {when}")
    return _r({"en": "Your reminders: {x}.", "hi": "आपके रिमाइंडर: {x}।", "mr": "तुमच्या आठवणी: {x}."}, lang,
              x="; ".join(parts))


def _todos_reply(data, lang):
    items = data or []
    if not items:
        return _r({"en": "Your to-do list is empty.", "hi": "आपकी लिस्ट खाली है।", "mr": "तुमची यादी रिकामी आहे."}, lang)
    shown = items[:7]
    return _r({"en": "You have {n} to-dos: {x}.", "hi": "लिस्ट में {n} काम हैं: {x}।", "mr": "यादीत {n} कामे आहेत: {x}."},
              lang, n=len(items), x=", ".join(shown))


ADDED = {"en": "Added {x} to your list.", "hi": "{x} लिस्ट में जोड़ दिया।", "mr": "{x} यादीत टाकलं."}
DONE = {"en": "Nice, {x} is done.", "hi": "बढ़िया, {x} हो गया।", "mr": "छान, {x} झालं."}
SAVED = {"en": "Got it, I'll remember that.", "hi": "ठीक है, याद रखूँगी।", "mr": "ठीक आहे, लक्षात ठेवेन."}
FORGOT = {"en": "Forgotten.", "hi": "भूल गई।", "mr": "विसरले."}
ALARM_OFF = {"en": "Alarm off. Have a good day!", "hi": "अलार्म बंद। आपका दिन अच्छा हो!",
             "mr": "अलार्म बंद. तुमचा दिवस छान जावो!"}
SNOOZED = {"en": "Okay, {n} more minutes.", "hi": "ठीक है, {n} मिनट और।", "mr": "ठीक आहे, अजून {n} मिनिटं."}

# --- patterns -----------------------------------------------------------------------------

_DISMISS = _rx(r"^(?:i'?m up|i am up|i'?m awake|i am awake|dismiss|turn (?:it|the alarm) off|alarm off|"
               r"(?:मैं )?उठ गया|(?:मैं )?उठ गई|उठ गये|अलार्म बंद करो|(?:मी )?उठलो|(?:मी )?उठले|अलार्म बंद कर|"
               r"uth gaya|uth gayi|uthlo|uthle|ok|okay|ठीक है)$")
_SNOOZE = _rx(r"^(?:snooze(?: (?:for )?(\d+)(?: minutes?)?)?|(\d+)? ?(?:more minutes|minutes? more)|"
              r"(\d+)? ?मिनट और|और (\d+)? ?मिनट|(\d+)? ?मिनिटं? अजून|अजून (\d+)? ?मिनिटं?|स्नूज़|स्नूझ)$")
_REMEMBER = [
    ("en", _rx(r"^(?:please\s+)?remember(?: that)?\s+(.{3,})$")),
    ("hi", _rx(r"^(?:याद रखना|याद रखो|याद रख लो)(?:\s+(?:कि|की))?\s+(.{3,})$")),
    ("hi", _rx(r"^(.{3,}?)\s+(?:याद रखना|याद रखो|याद रख लो)$")),
    ("hi", _rx(r"^(?:yaad rakhna|yaad rakho)(?:\s+ki)?\s+(.{3,})$")),
    ("mr", _rx(r"^(?:लक्षात ठेव|लक्षात ठेवा)(?:\s+(?:की|कि))?\s+(.{3,})$")),
    ("mr", _rx(r"^(.{3,}?)\s+(?:लक्षात ठेव|लक्षात ठेवा)$")),
]
_TODO_ADD = [
    ("en", _rx(r"^(?:please\s+)?(?:add|put)\s+(.+?)\s+(?:to|on|in)\s+(?:my\s+|the\s+)?(?:to-?do|to do|shopping)?\s*list$")),
    ("en", _rx(r"^(?:add\s+)?(?:a\s+)?to-?dos?[:,]?\s+(.+)$")),
    ("hi", _rx(r"^(?:मेरी\s+)?(?:लिस्ट|सूची)\s+में\s+(.+?)\s+(?:जोड़ो|जोड़ दो|डालो|डाल दो|लिखो|लिख दो)$")),
    ("hi", _rx(r"^(.+?)\s+(?:को\s+)?(?:मेरी\s+)?(?:लिस्ट|सूची)\s+में\s+(?:जोड़ो|जोड़ दो|डालो|डाल दो|लिखो|लिख दो)$")),
    ("hi", _rx(r"^(.+?)\s+(?:ko\s+)?(?:meri\s+)?list\s+(?:me|mein)\s+(?:daalo|daal do|add karo|jodo|likho)$")),
    ("mr", _rx(r"^(?:माझ्या\s+)?यादीत\s+(.+?)\s+(?:टाक|टाका|लिही|लिहा|जोड|जोडा)$")),
    ("mr", _rx(r"^(.+?)\s+(?:माझ्या\s+)?यादीत\s+(?:टाक|टाका|लिही|लिहा|जोड|जोडा)$")),
]
_TODO_LIST = [
    ("en", _rx(r"\b(?:what(?:'s| is) on|show|read|tell me)\s+(?:me\s+)?my\s+(?:to-?do|to do)(?:\s+list)?\b|"
               r"^(?:my\s+)?to-?do(?:s| list)$")),
    ("hi", _rx(r"(?:मेरी\s+)?लिस्ट\s+(?:दिखाओ|बताओ|पढ़ो|सुनाओ)|लिस्ट में क्या (?:है|हैं)|meri list (?:batao|dikhao)")),
    ("mr", _rx(r"(?:माझी\s+)?यादी\s+(?:सांग|दाखव|वाच|ऐकव)|यादीत काय आहे")),
]
_TODO_DONE = [
    ("en", _rx(r"^(?:mark|tick off|check off|cross off)\s+(.+?)(?:\s+as\s+(?:done|complete|finished))?$")),
    ("en", _rx(r"^(.+?)\s+is\s+(?:done|finished|complete)$")),
    ("hi", _rx(r"^(.+?)\s+(?:हो गया|हो गई|कर लिया|कर ली|ho gaya|kar liya)$")),
    ("mr", _rx(r"^(.+?)\s+(?:झालं|झाले|झाला|केलं|केले)$")),
]
_REMINDER_LIST = [
    ("en", _rx(r"\b(?:what are|show|list|tell me|read)\s+(?:me\s+)?my\s+(?:reminders|alarms)\b|^(?:my\s+)?reminders$|"
               r"\bany reminders\b")),
    ("hi", _rx(r"(?:मेरे|कौन से)\s+(?:रिमाइंडर|अलार्म)|रिमाइंडर (?:बताओ|दिखाओ)|mere reminder")),
    ("mr", _rx(r"माझ्या\s+आठवणी|माझे\s+(?:अलार्म|रिमाइंडर)|कोणत्या आठवणी")),
]
_BRIEFING = [
    ("en", _rx(r"\b(?:daily briefing|briefing|brief me|what(?:'s| is) my day(?: like)?|my day today|"
               r"what(?:'s| is) (?:on|planned) (?:for )?today|plan for today|what do i have today)\b|^good morning$")),
    ("hi", _rx(r"आज का (?:प्लान|प्रोग्राम|शेड्यूल|कार्यक्रम)|आज क्या (?:करना|है)|ब्रीफिंग|aaj ka plan|सुप्रभात$")),
    ("mr", _rx(r"आजचं (?:नियोजन|प्लॅन|वेळापत्रक)|आजचा (?:प्लॅन|कार्यक्रम)|आज काय आहे|aajcha plan")),
]
_FORGET = [
    ("en", _rx(r"^(?:please\s+)?forget (?:that|it|this|what i just said)$")),
    ("hi", _rx(r"^(?:(?:ये|यह|वो|इसे|उसे|यह बात|वो बात)\s+)?भूल जाओ$|^(?:ye|isse|use) bhool jao$|^bhool jao$")),
    ("mr", _rx(r"^(?:(?:हे|ते)\s+)?विसरून जा$|^विसर ते$")),
]


def match(text: str, hint: str):
    """An intents.Intent for a memory command, or None."""
    from intents import Intent  # avoid a cycle at import time
    t = _nfc(text).strip().rstrip(".!?।").strip()
    low = t.lower()
    lang = guess_lang(t, hint)

    if reminders.ringing():
        if _DISMISS.match(low):
            return Intent("dismiss_alarm", {}, lang, _r(ALARM_OFF, lang))
        m = _SNOOZE.match(low)
        if m:
            n = next((g for g in m.groups() if g), "5")
            return Intent("snooze_alarm", {"minutes": int(n)}, lang, _r(SNOOZED, lang, n=n))

    for tag, rx in _FORGET:
        if rx.match(low):
            return Intent("forget", {"what": "last"}, tag, _r(FORGOT, tag))
    for tag, rx in _TODO_LIST:
        if rx.search(low):
            return Intent("list_todos", {}, tag if tag != "en" else lang, reply_fn=_todos_reply)
    for tag, rx in _REMINDER_LIST:
        if rx.search(low):
            return Intent("list_reminders", {}, tag if tag != "en" else lang, reply_fn=_list_reminders_reply)
    for tag, rx in _BRIEFING:
        if rx.search(low):
            return Intent("daily_briefing", {}, tag if tag != "en" else lang,
                          reply_fn=lambda data, l: data if isinstance(data, str) else "")
    # Checked after the "list / briefing" questions: "मेरे रिमाइंडर बताओ" is a question, not a new reminder.
    if is_reminder_request(t) or (is_alarm(t) and len(t.split()) <= 8):
        w = parse(t)
        if w.at is not None:
            return Intent("set_reminder", {"what": w.rest, "when": t}, lang, reply_fn=_reminder_reply)
        return None  # "remind me to drink water" without a time: let the brain ask when

    for tag, rx in _TODO_ADD:
        m = rx.match(t)
        if m:
            item = m.group(1).strip()
            return Intent("add_todo", {"text": item}, tag, _r(ADDED, tag, x=item))
    for tag, rx in _TODO_DONE:
        m = rx.match(t)
        if m and todos.find(m.group(1)):  # only if it really is on the list
            item = todos.find(m.group(1)).text
            return Intent("complete_todo", {"text": item}, tag, _r(DONE, tag, x=item))
    for tag, rx in _REMEMBER:
        m = rx.match(t)
        if m:
            return Intent("remember", {"text": m.group(1).strip()}, tag, _r(SAVED, tag))
    return None
