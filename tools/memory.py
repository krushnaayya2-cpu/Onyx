"""Memory tools: facts and notes (searched by meaning), to-dos, reminders,
alarms, the daily briefing, forgetting, export and wipe."""
from __future__ import annotations

import datetime as dt
import time
from typing import Optional

from memory import backup, notes, reminders, speech, todos
from memory.timeparse import is_alarm, parse
from safety import context
from tools.registry import ToolResult, tool

_THIS = {"last", "that", "this", "it", "the last thing", "what i just said", "इसे", "यह", "वो", "उसे", "ते", "हे",
         "ये", "abhi wala", "आत्ताचं", "अभी वाला"}


def _ago(ts: float) -> str:
    days = (dt.date.today() - dt.date.fromtimestamp(ts)).days
    return "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"


# --- facts and notes -----------------------------------------------------------------

@tool
def remember(text: str) -> ToolResult:
    """Save a fact or note the user wants remembered (also lasting facts about them: name, family, likes)."""
    text = str(text).strip()
    if not text:
        return ToolResult(False, "nothing to remember")
    command, _ = context.command()
    mid = notes.add(text, "fact", context.lang(), command)
    return ToolResult(True, "saved", mid)


@tool(info=True)
def recall(query: str) -> ToolResult:
    """Search what the user told you before, by meaning ("what did I say about the car?")."""
    found = notes.search(str(query), limit=5, min_score=0.3, kinds=("fact", "note", "task"))
    if not found:
        return ToolResult(True, f"nothing remembered about '{query}'", [])
    lines = [f"({_ago(m.created)}, {m.kind}) {m.text}" for m in found]
    return ToolResult(True, "remembered: " + "; ".join(lines), [m.text for m in found])


def resolve_forget(what: str) -> Optional[notes.Memory]:
    """'that' / 'it' = the last thing saved; otherwise the best match."""
    w = str(what).strip().lower()
    if not w or w in _THIS:
        return notes.latest()
    found = notes.search(w, limit=1, min_score=0.35, kinds=("fact", "note", "task"))
    return found[0] if found else None


@tool(confirm="forget '{what}'")
def forget(what: str) -> ToolResult:
    """Forget a remembered fact or note ("that" = the last one saved). Asks the user first."""
    m = resolve_forget(what)
    if m is None:
        return ToolResult(False, f"I don't remember anything like '{what}'")
    notes.delete(m.id)
    return ToolResult(True, f"forgot: {m.text}", m.text)


# --- to-dos -----------------------------------------------------------------------

@tool
def add_todo(text: str) -> ToolResult:
    """Add something to the user's to-do list."""
    if not str(text).strip():
        return ToolResult(False, "nothing to add")
    t = todos.add(str(text), context.lang())
    return ToolResult(True, f"added to the to-do list: {t.text}", t.text)


@tool(info=True)
def list_todos() -> ToolResult:
    """What is on the user's to-do list."""
    items = todos.pending()
    if not items:
        return ToolResult(True, "the to-do list is empty", [])
    return ToolResult(True, f"{len(items)} to-dos: " + "; ".join(t.text for t in items), [t.text for t in items])


@tool
def complete_todo(text: str) -> ToolResult:
    """Tick off a to-do as done."""
    t = todos.find(str(text))
    if t is None:
        return ToolResult(False, f"'{text}' is not on the to-do list")
    todos.complete(t.id)
    return ToolResult(True, f"done: {t.text}", t.text)


# --- reminders and alarms -----------------------------------------------------------

@tool(info=True)
def set_reminder(what: str, when: str) -> ToolResult:
    """Set a reminder or alarm. 'when' = the user's own words for the time ("kal subah 7 baje",
    "in 10 minutes", "every Monday at 9"). 'what' = what to remind about ("" for a plain alarm)."""
    alarm = is_alarm(f"{what} {when}")
    w = parse(str(when), alarm=alarm)
    if w.at is None:
        w = parse(f"{what} {when}", alarm=alarm)
    if w.at is None:
        return ToolResult(False, f"I couldn't understand the time '{when}'")
    if w.at <= dt.datetime.now() - dt.timedelta(minutes=1):
        return ToolResult(False, f"{w.at:%d %b %H:%M} is in the past")
    text = str(what).strip() or (w.rest if w.rest and w.rest != str(when).strip() else "")
    lang = context.lang()
    r = reminders.add(text, w.at, lang, "alarm" if alarm else "reminder", w.recur)
    spoken = speech.reminder_set(text, w.at, r.kind, w.recur, lang)
    data = {"id": r.id, "at": w.at.isoformat(), "kind": r.kind, "recur": w.recur, "text": text, "spoken": spoken}
    return ToolResult(True, f"{r.kind} set for {w.at:%A %d %B %Y at %I:%M %p}"
                            + (f" ({w.recur})" if w.recur else "") + (f": {text}" if text else ""), data)


@tool(info=True)
def list_reminders() -> ToolResult:
    """The user's upcoming reminders and alarms."""
    items = reminders.upcoming()
    if not items:
        return ToolResult(True, "no reminders set", [])
    lines = [f"{r.due_dt:%a %d %b %I:%M %p} {r.kind}" + (f" ({r.recur})" if r.recur else "") +
             (f": {r.text}" if r.text else "") for r in items]
    return ToolResult(True, f"{len(items)} upcoming: " + "; ".join(lines), [r.id for r in items])


@tool
def cancel_reminder(what: str) -> ToolResult:
    """Cancel a reminder or alarm (by what it's about, or "alarm")."""
    r = reminders.find(str(what))
    if r is None:
        return ToolResult(False, f"no reminder like '{what}'")
    reminders.cancel(r.id)
    return ToolResult(True, f"cancelled the {r.kind} for {r.due_dt:%a %I:%M %p}" + (f": {r.text}" if r.text else ""))


@tool
def dismiss_alarm() -> ToolResult:
    """Stop a ringing alarm ("I'm up")."""
    n = reminders.dismiss_ringing()
    return ToolResult(n > 0, "alarm off" if n else "no alarm is ringing")


@tool
def snooze_alarm(minutes: int = 5) -> ToolResult:
    """Snooze a ringing alarm for a few minutes."""
    try:
        m = max(1, min(60, int(minutes)))
    except (TypeError, ValueError):
        m = 5
    n = reminders.snooze(m)
    return ToolResult(n > 0, f"snoozed for {m} minutes" if n else "no alarm is ringing", m)


@tool(info=True)
def daily_briefing() -> ToolResult:
    """Today's date, the rest of today's reminders, missed reminders and the to-do list."""
    from config import BRIEFING_TODOS
    now = dt.datetime.now()
    end = dt.datetime.combine(now.date() + dt.timedelta(days=1), dt.time())
    text = speech.briefing(now, reminders.between(now, end), todos.pending(),
                           reminders.missed_since(time.time() - 86400), context.lang(), BRIEFING_TODOS)
    return ToolResult(True, text, text)


# --- export / wipe ----------------------------------------------------------------------

@tool
def export_memory() -> ToolResult:
    """Save everything Onyx remembers to a JSON file (in Documents)."""
    from tools import paths
    folder = paths.user_folder("documents") or paths.home()
    p = backup.export(folder / f"Onyx memory {dt.datetime.now():%Y-%m-%d %H-%M}.json")
    return ToolResult(True, f"exported to {p.name} in {p.parent.name}", str(p))


@tool(confirm="erase everything I remember: facts, notes, to-dos, reminders and conversation (a backup is kept)")
def wipe_memory() -> ToolResult:
    """Erase ALL memory. Asks first; a backup file is written before erasing."""
    c = backup.counts()
    p = backup.wipe()
    return ToolResult(True, f"erased {sum(c.values())} items; backup at {p.name}", str(p))
