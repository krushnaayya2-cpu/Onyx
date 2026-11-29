import datetime as dt

import pytest

from memory.timeparse import is_alarm, next_occurrence, parse

NOW = dt.datetime(2026, 11, 29, 15, 0)  # a Sunday, 3 PM

CASES = [
    # (said, expected time, recurrence, what's left)
    ("kal subah 7 vajta uthav", "2026-11-30 07:00", None, ""),
    ("remind me in 10 minutes to call mom", "2026-11-29 15:10", None, "call mom"),
    ("remind me in half an hour to check the oven", "2026-11-29 15:30", None, "check the oven"),
    ("शाम साढ़े 6 बजे दवाई लेना याद दिलाना", "2026-11-29 18:30", None, "दवाई लेना"),
    ("परवा दुपारी 3 वाजता डॉक्टरकडे जायचं आठवण करून दे", "2026-12-01 15:00", None, "डॉक्टरकडे जायचं"),
    ("दर सोमवारी सकाळी 9 वाजता मीटिंग", "2026-11-30 09:00", "weekly:0", "मीटिंग"),
    ("every day at 8 am drink water", "2026-11-30 08:00", "daily", "drink water"),
    ("remind me at 5 to call Ravi", "2026-11-29 17:00", None, "call Ravi"),
    ("remind me at 2 to send the report", "2026-11-30 14:00", None, "send the report"),
    ("wake me up at 6:30 tomorrow", "2026-11-30 06:30", None, ""),
    ("tomorrow at 7 remind me to go jogging", "2026-11-30 07:00", None, "go jogging"),
    ("कल सुबह 7 बजे उठा देना", "2026-11-30 07:00", None, ""),
    ("10 मिनट में चाय याद दिलाना", "2026-11-29 15:10", None, "चाय"),
    ("अर्ध्या तासाने गॅस बंद करायची आठवण करून दे", "2026-11-29 15:30", None, "गॅस बंद करायची"),
    ("5 मिनिटांनी आठवण कर", "2026-11-29 15:05", None, ""),
    ("remind me tonight at 10 to lock the door", "2026-11-29 22:00", None, "lock the door"),
    ("remind me on friday at 4 pm about the meeting", "2026-12-04 16:00", None, "the meeting"),
    ("remind me on 5th december to pay rent", "2026-12-05 08:00", None, "pay rent"),
    ("set an alarm for 5:45 am", "2026-11-30 05:45", None, ""),
    ("alarm 7 baje", "2026-11-30 07:00", None, ""),
    ("kal subah saat baje uthana", "2026-11-30 07:00", None, ""),
    ("सवा आठ बजे मीटिंग याद दिलाना", "2026-11-29 20:15", None, "मीटिंग"),
    ("पौने नौ बजे बस पकड़नी है याद दिलाना", "2026-11-29 20:45", None, "बस पकड़नी"),
    ("उद्या सकाळी साडे सहा वाजता उठव", "2026-11-30 06:30", None, ""),
    ("remind me tomorrow to buy milk", "2026-11-30 08:00", None, "buy milk"),
    ("रोज रात 10 बजे दवाई याद दिलाना", "2026-11-29 22:00", "daily", "दवाई"),
    ("remind me at noon to eat lunch", "2026-11-30 12:00", None, "eat lunch"),
    ("in 2 hours remind me to stretch", "2026-11-29 17:00", None, "stretch"),
    ("weekdays at 9 am standup", "2026-11-30 09:00", "weekdays", "standup"),
    ("डेढ़ बजे खाना याद दिलाना", "2026-11-30 13:30", None, "खाना"),
    ("remind me at 1:30 to pick up kids", "2026-11-30 13:30", None, "pick up kids"),
    ("परसों शाम 5 बजे मम्मी को फोन करना याद दिलाना", "2026-12-01 17:00", None, "मम्मी को फोन"),
    ("remind me tomorrow evening to water plants", "2026-11-30 18:00", None, "water plants"),
    ("उद्या दुपारी 1 वाजता जेवणाची आठवण कर", "2026-11-30 13:00", None, "जेवणाची"),
    ("in 45 minutes remind me to take the cake out", "2026-11-29 15:45", None, "take the cake out"),
    ("कल सुबह ७ बजे उठाना", "2026-11-30 07:00", None, ""),  # Devanagari digits
]


@pytest.mark.parametrize("said,at,recur,rest", CASES)
def test_parse(said, at, recur, rest):
    w = parse(said, NOW)
    assert w.at == dt.datetime.fromisoformat(at), said
    assert w.recur == recur
    assert w.rest == rest


@pytest.mark.parametrize("said", ["remind me to call 3 people", "remind me to drink water", "open notepad",
                                  "I have 3 kids", "meet at 3 gates"])
def test_no_time(said):
    assert parse(said, NOW).at is None


def test_alarm_words():
    assert is_alarm("kal subah 7 vajta uthav") and is_alarm("set an alarm") and is_alarm("मला उठव")
    assert not is_alarm("remind me to call mom")


def test_repeating():
    at = dt.datetime(2026, 11, 30, 9, 0)
    assert next_occurrence(at, "daily", at) == dt.datetime(2026, 12, 1, 9, 0)
    assert next_occurrence(at, "weekly:0", at) == dt.datetime(2026, 12, 7, 9, 0)
    fri = dt.datetime(2026, 12, 4, 9, 0)
    assert next_occurrence(fri, "weekdays", fri) == dt.datetime(2026, 12, 7, 9, 0)  # skips the weekend
    assert next_occurrence(at, None, at) is None
