"""Reminders fire on time (real clock), survive restarts, catch up after the
PC was off, repeat, ring alarms until dismissed, and speak in Hindi/Marathi."""
import datetime as dt
import threading
import time

import pytest

import config
from memory import db, reminders, speech
from memory.reminders import Scheduler


@pytest.fixture
def fired():
    log = []
    ev = threading.Event()

    def on_fire(r):
        log.append((time.time(), r))
        ev.set()
    yield log, ev, on_fire
    if reminders.scheduler:
        reminders.scheduler.stop()
        reminders.scheduler = None


def start(on_fire):
    reminders.scheduler = Scheduler(on_fire)
    reminders.scheduler.start()
    return reminders.scheduler


def test_reminder_fires_on_time(fired):
    log, ev, on_fire = fired
    start(on_fire)
    due = dt.datetime.now() + dt.timedelta(seconds=1.5)
    reminders.add("call mom", due, "en")
    assert ev.wait(5)
    t, r = log[0]
    assert r.text == "call mom"
    assert due.timestamp() <= t <= due.timestamp() + 0.5, f"fired {t - due.timestamp():+.2f}s from due"
    assert wait_for(lambda: reminders.get(r.id).status == "done")


def test_reminder_survives_restart(fired):
    log, ev, on_fire = fired
    reminders.add("take medicine", dt.datetime.now() + dt.timedelta(seconds=1.2), "hi")
    db._ready.clear()  # restart: nothing in memory, only the database file
    start(on_fire)
    assert ev.wait(5)
    assert log[0][1].text == "take medicine" and log[0][1].lang == "hi"


def test_missed_while_pc_was_off(fired):
    log, ev, on_fire = fired
    now = dt.datetime.now()
    recent = reminders.add("submit form", now - dt.timedelta(hours=1), "en")
    old = reminders.add("ancient thing", now - dt.timedelta(days=2), "en")
    daily = reminders.add("water plants", now - dt.timedelta(days=2), "en", recur="daily")
    alarm = reminders.add("", now - dt.timedelta(hours=1), "en", kind="alarm")
    start(on_fire)
    said = [r.text for _, r in log]
    assert said == ["submit form"] and log[0][1].late_by > 3000  # announced as late
    assert reminders.get(old.id).status == "missed"
    assert reminders.get(alarm.id).status == "missed"  # an hour-old alarm doesn't ring now
    d = reminders.get(daily.id)
    assert d.status == "pending" and d.due > time.time()  # moved to its next day
    assert reminders.get(recent.id).status == "done"


def test_repeating_reminder_moves_to_next_day(fired, monkeypatch):
    log, ev, on_fire = fired
    s = Scheduler(on_fire)
    r = reminders.add("standup", dt.datetime.now() - dt.timedelta(seconds=1), "en", recur="daily")
    s.fire_due()
    again = reminders.get(r.id)
    assert again.status == "pending" and abs(again.due - (r.due + 86400)) < 1


def test_alarm_rings_until_dismissed(fired, monkeypatch):
    log, ev, on_fire = fired
    monkeypatch.setattr(config, "ALARM_REPEAT_SECONDS", 0.3)
    monkeypatch.setattr(config, "ALARM_REPEATS", 5)
    start(on_fire)
    reminders.add("", dt.datetime.now() + dt.timedelta(seconds=0.2), "mr", kind="alarm")
    deadline = time.time() + 5
    while len(log) < 3 and time.time() < deadline:
        time.sleep(0.05)
    assert len(log) >= 3  # rang, rang again, rang again
    assert reminders.dismiss_ringing() == 1
    n = len(log)
    time.sleep(0.8)
    assert len(log) == n  # silent after "I'm up"


def test_alarm_gives_up_after_max_rings(fired, monkeypatch):
    log, ev, on_fire = fired
    monkeypatch.setattr(config, "ALARM_REPEAT_SECONDS", 0.2)
    monkeypatch.setattr(config, "ALARM_REPEATS", 3)
    start(on_fire)
    r = reminders.add("", dt.datetime.now(), "en", kind="alarm")
    time.sleep(1.5)
    assert len(log) == 3 and reminders.get(r.id).status == "done"


def test_snooze(fired):
    log, ev, on_fire = fired
    s = Scheduler(on_fire)
    r = reminders.add("", dt.datetime.now() - dt.timedelta(seconds=1), "en", kind="alarm")
    s.fire_due()
    assert reminders.get(r.id).status == "ringing"
    assert reminders.snooze(5) == 1
    assert abs(reminders.get(r.id).due - (time.time() + 300)) < 2


def test_kill_switch_silences_a_ringing_alarm(rig):
    from safety.killswitch import kill
    s = Scheduler(lambda r: None)
    r = reminders.add("", dt.datetime.now() - dt.timedelta(seconds=1), "en", kind="alarm")
    s.fire_due()
    kill.trigger("test")
    kill.reset()
    assert reminders.get(r.id).status == "done"


from tests.test_loop import idle, rig, wait_for  # noqa: E402,F401


def test_spoken_marathi_alarm_end_to_end(rig):
    """'Onyx, kal subah 7 vajta uthav' -> an alarm tomorrow 7:00, confirmed in Marathi."""
    rig.speak("Onyx, kal subah 7 vajta uthav", "hi")
    assert wait_for(lambda: rig.synth.spoken)
    assert idle(rig)
    [r] = reminders.upcoming()
    tomorrow7 = dt.datetime.combine(dt.date.today() + dt.timedelta(days=1), dt.time(7, 0))
    assert r.kind == "alarm" and r.due_dt == tomorrow7 and r.lang == "mr"
    assert rig.synth.spoken[-1] == ("उद्या सकाळी 7 वाजताचा अलार्म लावला.", "mr")
    assert rig.ollama.requests == []  # no model needed


def test_spoken_hindi_reminder_and_announcement(rig):
    rig.speak("ओनिक्स, 10 मिनट में दवाई लेना याद दिलाना", "hi")
    assert wait_for(lambda: rig.synth.spoken) and idle(rig)
    [r] = reminders.upcoming()
    assert r.text == "दवाई लेना" and r.lang == "hi"
    assert rig.synth.spoken[-1][0].startswith("ठीक है, आज")
    r.late_by = 0
    rig.a.announce(r)  # what the scheduler calls when it's due
    assert wait_for(lambda: rig.synth.spoken[-1] == ("याद दिला रही हूँ: दवाई लेना।", "hi"))


def test_announcements_in_three_languages():
    seven = dt.datetime(2026, 11, 30, 7, 0)
    assert speech.announce("", "alarm", seven, "en") == "Good morning! It's 7 AM. Time to wake up."
    assert speech.announce("", "alarm", seven, "hi") == "सुप्रभात! सुबह 7 बजे हो गए, उठने का समय है।"
    assert speech.announce("", "alarm", seven, "mr") == "सुप्रभात! सकाळी 7 वाजता झाले, उठायची वेळ झाली."
    five = dt.datetime(2026, 11, 30, 17, 0)
    assert speech.announce("call mom", "reminder", five, "en", late_by=3600) == \
        "You had a reminder at 5 PM: call mom."
    assert speech.announce("आईला फोन", "reminder", five, "mr") == "आठवण: आईला फोन."


def test_briefing(rig, monkeypatch):
    from memory import todos
    now = dt.datetime.now()
    later = now + dt.timedelta(minutes=30)
    if later.date() != now.date():
        pytest.skip("too close to midnight for a 'today' reminder")
    reminders.add("call mom", later, "en")
    for t in ["buy milk", "renew insurance"]:
        todos.add(t)
    rig.speak("Onyx, what's my day like", "en")
    assert wait_for(lambda: rig.synth.spoken) and idle(rig)
    said = rig.synth.spoken[-1][0]
    assert "You have 1 reminder today: call mom at" in said
    assert "On your to-do list: buy milk and renew insurance." in said
    rig.speak("ओनिक्स, आजचं नियोजन सांग", "mr")
    assert wait_for(lambda: len(rig.synth.spoken) >= 2) and idle(rig)
    said, lang = rig.synth.spoken[-1]
    assert lang == "mr" and "आज 1 आठवणी आहेत" in said and "दूध" not in said and "buy milk" in said


@pytest.mark.parametrize("said,tool", [
    ("मेरे रिमाइंडर बताओ", "list_reminders"), ("माझ्या आठवणी सांग", "list_reminders"),
    ("what are my reminders", "list_reminders"), ("रिमाइंडर लगा दो कल 5 बजे", "set_reminder"),
    ("set a reminder for tomorrow 9 am to pay rent", "set_reminder"),
])
def test_asking_about_reminders_is_not_setting_one(said, tool):
    import intents
    assert intents.match(said, "hi").tool == tool
