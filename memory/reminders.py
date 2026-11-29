"""Reminders and alarms, and the scheduler that says them at the right time.

The scheduler thread sleeps until the next reminder is due (at most 30 s, so
waking the PC from sleep is noticed quickly), then fires everything due.
Repeating reminders move to their next time; alarms ring again every
ALARM_REPEAT_SECONDS until dismissed (or ALARM_REPEATS times).
Reminders missed while the PC was off are announced at the next start.
"""
from __future__ import annotations

import datetime as dt
import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import config
from memory import db
from memory.timeparse import next_occurrence
from voice.text import normalize, similar

log = logging.getLogger("onyx.reminders")


@dataclass
class Reminder:
    id: int
    text: str
    lang: Optional[str]
    kind: str  # reminder | alarm
    due: float
    recur: Optional[str]
    status: str
    rings: int = 0
    late_by: float = 0.0  # seconds late when fired (PC was asleep/off)

    @property
    def due_dt(self) -> dt.datetime:
        return dt.datetime.fromtimestamp(self.due)


def _row(r) -> Reminder:
    return Reminder(r["id"], r["text"], r["lang"], r["kind"], r["due"], r["recur"], r["status"], r["rings"])


def add(text: str, at: dt.datetime, lang: Optional[str] = None, kind: str = "reminder",
        recur: Optional[str] = None) -> Reminder:
    with db.connect() as con:
        cur = con.execute("INSERT INTO reminders (created, text, lang, kind, due, recur) VALUES (?, ?, ?, ?, ?, ?)",
                          (time.time(), text, lang, kind, at.timestamp(), recur))
        rid = cur.lastrowid
    if scheduler is not None:
        scheduler.wake()
    return get(rid)


def get(rid: int) -> Optional[Reminder]:
    with db.connect() as con:
        r = con.execute("SELECT * FROM reminders WHERE id = ?", (rid,)).fetchone()
    return _row(r) if r else None


def upcoming(limit: int = 20) -> list[Reminder]:
    with db.connect() as con:
        rows = con.execute("SELECT * FROM reminders WHERE status IN ('pending', 'ringing') ORDER BY due LIMIT ?",
                           (limit,)).fetchall()
    return [_row(r) for r in rows]


def between(start: dt.datetime, end: dt.datetime) -> list[Reminder]:
    with db.connect() as con:
        rows = con.execute("SELECT * FROM reminders WHERE status = 'pending' AND due >= ? AND due < ? ORDER BY due",
                           (start.timestamp(), end.timestamp())).fetchall()
    return [_row(r) for r in rows]


def missed_since(since: float) -> list[Reminder]:
    with db.connect() as con:
        rows = con.execute("SELECT * FROM reminders WHERE status = 'missed' AND due >= ? ORDER BY due",
                           (since,)).fetchall()
    return [_row(r) for r in rows]


def find(text: str) -> Optional[Reminder]:
    q = normalize(text)
    best, score = None, 0.0
    for r in upcoming(100):
        n = normalize(r.text or r.kind)
        s = 1.0 if q == n else (0.9 if q and (q in n or n in q) else similar(q, n))
        if s > score:
            best, score = r, s
    return best if score >= 0.6 else None


def cancel(rid: int) -> None:
    with db.connect() as con:
        con.execute("UPDATE reminders SET status = 'cancelled' WHERE id = ?", (rid,))


def ringing() -> list[Reminder]:
    with db.connect() as con:
        rows = con.execute("SELECT * FROM reminders WHERE status = 'ringing'").fetchall()
    return [_row(r) for r in rows]


def dismiss_ringing() -> int:
    """'I'm up' / stop: silence ringing alarms (repeating ones move to their next day)."""
    n = 0
    for r in ringing():
        _finish(r, time.time())
        n += 1
    if n and scheduler is not None:
        scheduler.wake()
    return n


def snooze(minutes: int = config.SNOOZE_MINUTES) -> int:
    n = 0
    with db.connect() as con:
        for r in con.execute("SELECT id FROM reminders WHERE status = 'ringing'").fetchall():
            con.execute("UPDATE reminders SET status = 'pending', rings = 0, due = ? WHERE id = ?",
                        (time.time() + minutes * 60, r["id"]))
            n += 1
    if n and scheduler is not None:
        scheduler.wake()
    return n


def _finish(r: Reminder, now: float) -> None:
    """After a reminder has been said: done, or move a repeating one to its next time."""
    nxt = next_occurrence(r.due_dt, r.recur, dt.datetime.fromtimestamp(now))
    with db.connect() as con:
        if nxt:
            con.execute("UPDATE reminders SET status = 'pending', rings = 0, due = ?, fired_at = ? WHERE id = ?",
                        (nxt.timestamp(), now, r.id))
        else:
            con.execute("UPDATE reminders SET status = 'done', fired_at = ? WHERE id = ?", (now, r.id))


class Scheduler:
    """Fires reminders on time. on_fire(reminder) is called from this thread."""

    def __init__(self, on_fire: Callable[[Reminder], None], clock: Callable[[], float] = time.time):
        self.on_fire = on_fire
        self.clock = clock
        self._wake = threading.Event()
        self._stop = threading.Event()
        self.thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self.catch_up()
        self.thread = threading.Thread(target=self._run, name="reminders", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def wake(self) -> None:
        """A reminder was added or changed: re-check the next due time now."""
        self._wake.set()

    def catch_up(self) -> list[Reminder]:
        """At start-up: reminders that came due while Onyx wasn't running."""
        now = self.clock()
        recent = now - config.REMINDER_MISSED_HOURS * 3600
        announced = []
        with db.connect() as con:
            rows = con.execute("SELECT * FROM reminders WHERE status IN ('pending', 'ringing') AND due < ?",
                               (now - 60,)).fetchall()
        for row in rows:
            r = _row(row)
            if r.due >= recent and r.kind == "reminder":
                r.late_by = now - r.due
                announced.append(r)
                self._say(r)
                _finish(r, now)
            else:
                # Old, or an alarm long past: don't ring now. Repeating ones move on.
                nxt = next_occurrence(r.due_dt, r.recur, dt.datetime.fromtimestamp(now))
                with db.connect() as con:
                    if nxt:
                        con.execute("UPDATE reminders SET status = 'pending', rings = 0, due = ? WHERE id = ?",
                                    (nxt.timestamp(), r.id))
                    else:
                        con.execute("UPDATE reminders SET status = 'missed' WHERE id = ?", (r.id,))
        return announced

    def _say(self, r: Reminder) -> None:
        try:
            self.on_fire(r)
        except Exception:
            log.exception("announcing a reminder failed")

    def fire_due(self) -> list[Reminder]:
        now = self.clock()
        with db.connect() as con:
            rows = con.execute("SELECT * FROM reminders WHERE status IN ('pending', 'ringing') AND due <= ? "
                               "ORDER BY due", (now,)).fetchall()
        fired = []
        for row in rows:
            r = _row(row)
            r.late_by = max(0.0, now - r.due)
            log.info("reminder due: %s (%s, %.1fs late)", r.text, r.kind, r.late_by)
            self._say(r)
            fired.append(r)
            if r.kind == "alarm" and r.rings + 1 < config.ALARM_REPEATS:
                with db.connect() as con:
                    con.execute("UPDATE reminders SET status = 'ringing', rings = rings + 1, due = ?, fired_at = ? "
                                "WHERE id = ?", (now + config.ALARM_REPEAT_SECONDS, now, r.id))
            else:
                _finish(r, now)
        return fired

    def seconds_to_next(self) -> float:
        with db.connect() as con:
            row = con.execute("SELECT MIN(due) AS d FROM reminders WHERE status IN ('pending', 'ringing')").fetchone()
        if row is None or row["d"] is None:
            return 30.0
        return max(0.0, min(30.0, row["d"] - self.clock()))

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.fire_due()
                wait = self.seconds_to_next()
            except Exception:
                log.exception("scheduler error")
                wait = 5.0
            self._wake.wait(wait)
            self._wake.clear()


scheduler: Optional[Scheduler] = None  # set by main.py
