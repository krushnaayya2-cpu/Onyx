"""How memory things are said aloud in English, Hindi and Marathi:
times ("शाम 5 बजे", "संध्याकाळी 5 वाजता"), reminders, alarms, the briefing."""
from __future__ import annotations

import datetime as dt
from typing import Optional

DAYS = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    "mr": ["सोमवार", "मंगळवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
}
MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "mr": ["जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून", "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर", "नोव्हेंबर",
           "डिसेंबर"],
}


def _lang(lang: Optional[str]) -> str:
    return lang if lang in ("en", "hi", "mr") else "en"


def say_time(t: dt.datetime, lang: Optional[str]) -> str:
    """'5:30 PM' / 'शाम 5:30 बजे' / 'संध्याकाळी 5:30 वाजता'."""
    lang = _lang(lang)
    h12 = t.hour % 12 or 12
    clock = f"{h12}" if t.minute == 0 else f"{h12}:{t.minute:02d}"
    if lang == "en":
        if t.hour == 12 and t.minute == 0:
            return "noon"
        return f"{clock} {'AM' if t.hour < 12 else 'PM'}"
    h = t.hour
    if lang == "hi":
        part = "सुबह" if 4 <= h < 12 else "दोपहर" if h < 16 else "शाम" if h < 20 else "रात"
        return f"{part} {clock} बजे"
    part = "सकाळी" if 4 <= h < 12 else "दुपारी" if h < 16 else "संध्याकाळी" if h < 20 else "रात्री"
    return f"{part} {clock} वाजता"


def say_day(d: dt.date, lang: Optional[str], today: Optional[dt.date] = None) -> str:
    lang = _lang(lang)
    today = today or dt.date.today()
    delta = (d - today).days
    rel = {"en": {0: "today", 1: "tomorrow", 2: "the day after tomorrow"},
           "hi": {0: "आज", 1: "कल", 2: "परसों"},
           "mr": {0: "आज", 1: "उद्या", 2: "परवा"}}[lang]
    if delta in rel:
        return rel[delta]
    if 0 < delta < 7:
        return ("on " if lang == "en" else "") + DAYS[lang][d.weekday()]
    return f"{d.day} {MONTHS[lang][d.month - 1]}"


def say_when(t: dt.datetime, lang: Optional[str], now: Optional[dt.datetime] = None) -> str:
    """'tomorrow at 7 AM' / 'कल सुबह 7 बजे' / 'उद्या सकाळी 7 वाजता'."""
    lang = _lang(lang)
    now = now or dt.datetime.now()
    day = say_day(t.date(), lang, now.date())
    if lang == "en":
        return f"{day} at {say_time(t, lang)}"
    return f"{day} {say_time(t, lang)}"


RECUR = {
    "daily": {"en": "every day", "hi": "रोज़", "mr": "रोज"},
    "weekdays": {"en": "every weekday", "hi": "हर कामकाजी दिन", "mr": "दर कामाच्या दिवशी"},
}


def say_recur(recur: Optional[str], lang: str) -> str:
    if not recur:
        return ""
    if recur.startswith("weekly:"):
        d = int(recur.split(":")[1])
        return {"en": f"every {DAYS['en'][d]}", "hi": f"हर {DAYS['hi'][d]}", "mr": f"दर {DAYS['mr'][d]}ी"}[lang]
    return RECUR[recur][lang]


def reminder_set(text: str, at: dt.datetime, kind: str, recur: Optional[str], lang: Optional[str],
                 now: Optional[dt.datetime] = None) -> str:
    lang = _lang(lang)
    when = say_when(at, lang, now)
    if recur:
        when = f"{say_recur(recur, lang)}, {say_time(at, lang)}" if lang != "en" else \
            f"{say_recur(recur, lang)} at {say_time(at, lang)}"
    if kind == "alarm":
        return {"en": f"Alarm set for {when}.", "hi": f"{when} का अलार्म लगा दिया।",
                "mr": f"{when}चा अलार्म लावला."}[lang]
    if lang == "en":
        return f"Okay, I'll remind you {when}" + (f" to {text}." if text else ".")
    if lang == "hi":
        return f"ठीक है, {when} याद दिला दूँगी" + (f": {text}।" if text else "।")
    return f"ठीक आहे, {when} आठवण करून देईन" + (f": {text}." if text else ".")


def announce(text: str, kind: str, due: dt.datetime, lang: Optional[str], late_by: float = 0) -> str:
    """What Onyx says when a reminder fires."""
    lang = _lang(lang)
    late = late_by > 120
    t = say_time(due, lang)
    if kind == "alarm":
        morning = due.hour < 12
        if lang == "en":
            s = (f"Good morning! It's {t}. Time to wake up." if morning else f"It's {t}. This is your alarm.")
        elif lang == "hi":
            s = f"सुप्रभात! {t} हो गए, उठने का समय है।" if morning else f"{t} हो गए। यह आपका अलार्म है।"
        else:
            s = f"सुप्रभात! {t} झाले, उठायची वेळ झाली." if morning else f"{t} झाले. हा तुमचा अलार्म."
        return s + (f" {text}." if text else "")
    if lang == "en":
        return (f"You had a reminder at {t}: {text}." if late else f"Reminder: {text}.")
    if lang == "hi":
        return (f"{t} का रिमाइंडर छूट गया था: {text}।" if late else f"याद दिला रही हूँ: {text}।")
    return (f"{t}ची आठवण राहून गेली होती: {text}." if late else f"आठवण: {text}.")


def _join(items: list[str], lang: str) -> str:
    if len(items) <= 1:
        return "".join(items)
    word = {"en": "and", "hi": "और", "mr": "आणि"}[lang]
    return ", ".join(items[:-1]) + f" {word} " + items[-1]


def briefing(now: dt.datetime, today_reminders: list, todos: list, missed: list, lang: Optional[str],
             max_todos: int = 5) -> str:
    lang = _lang(lang)
    h = now.hour
    greet = {"en": ["Good morning", "Good afternoon", "Good evening"],
             "hi": ["सुप्रभात", "नमस्ते", "शुभ संध्या"],
             "mr": ["सुप्रभात", "नमस्कार", "शुभ संध्याकाळ"]}[lang][0 if h < 12 else 1 if h < 17 else 2]
    day = f"{DAYS[lang][now.weekday()]}, {now.day} {MONTHS[lang][now.month - 1]}"
    parts = [{"en": f"{greet}! It's {day}.", "hi": f"{greet}! आज {day} है।", "mr": f"{greet}! आज {day}."}[lang]]
    rem = [f"{r.text or {'en': 'alarm', 'hi': 'अलार्म', 'mr': 'अलार्म'}[lang]} "
           f"{('at ' if lang == 'en' else '')}{say_time(r.due_dt, lang)}" for r in today_reminders]
    n = len(rem)
    if n:
        parts.append({"en": f"You have {n} reminder{'s' if n > 1 else ''} today: {_join(rem, lang)}.",
                      "hi": f"आज {n} रिमाइंडर हैं: {_join(rem, lang)}।",
                      "mr": f"आज {n} आठवणी आहेत: {_join(rem, lang)}."}[lang])
    else:
        parts.append({"en": "No reminders for the rest of today.", "hi": "आज के लिए कोई रिमाइंडर नहीं है।",
                      "mr": "आज कोणतीही आठवण नाही."}[lang])
    if missed:
        m = _join([x.text or "alarm" for x in missed], lang)
        parts.append({"en": f"You missed: {m}.", "hi": f"छूटे हुए रिमाइंडर: {m}।",
                      "mr": f"राहून गेलेल्या आठवणी: {m}."}[lang])
    if todos:
        shown = [t.text for t in todos[:max_todos]]
        more = len(todos) - len(shown)
        tail = {"en": f", and {more} more", "hi": f", और {more} काम", "mr": f", आणि आणखी {more}"}[lang] if more else ""
        parts.append({"en": f"On your to-do list: {_join(shown, lang)}{tail}.",
                      "hi": f"आपकी लिस्ट में: {_join(shown, lang)}{tail}।",
                      "mr": f"तुमच्या यादीत: {_join(shown, lang)}{tail}."}[lang])
    else:
        parts.append({"en": "Your to-do list is empty.", "hi": "आपकी लिस्ट खाली है।", "mr": "तुमची यादी रिकामी आहे."}[lang])
    return " ".join(parts)
