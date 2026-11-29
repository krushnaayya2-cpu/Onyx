import pytest

from voice.wake import match_wake

ADDRESSED = [
    ("Onyx, open Notepad.", "open Notepad"),
    ("Hey Onyx open notepad", "open notepad"),
    ("ok onyx open chrome", "open chrome"),
    ("onix open notepad", "open notepad"),
    ("On X, open notepad", "open notepad"),  # Whisper splitting the word
    ("O nix open notepad", "open notepad"),
    ("Onix, what time is it?", "what time is it"),
    ("Onyx.", ""),
    ("Hey Onyx", ""),
    # Hindi
    ("ओनिक्स, नोटपैड खोलो।", "नोटपैड खोलो"),
    ("अरे ओनिक्स नोटपैड ओपन करो", "नोटपैड ओपन करो"),
    ("ऑनिक्स नोटपैड खोलो", "नोटपैड खोलो"),
    ("ओ निक्स नोटपैड खोलो", "नोटपैड खोलो"),
    ("Oniks notepad kholo", "notepad kholo"),
    # Marathi
    ("ओनिक्स नोटपॅड उघड", "नोटपॅड उघड"),
    ("ओनेक्स नोटपॅड उघडा", "नोटपॅड उघडा"),
    ("ओनिकस नोटपॅड उघडा", "नोटपॅड उघडा"),
]

RANDOM_SPEECH = [
    "my onyx ring is nice",  # wake word not first
    "tell onyx to wait",
    "hey there onyx",
    "One more thing",
    "one x",
    "Only one",
    "I want onions",
    "on the next page",
    "Annex the file",
    "Unix is great",
    "Phonics class",
    "Oh nice",
    "Open notepad",  # a command without the wake word
    "नोटपैड खोलो",
    "",
]


@pytest.mark.parametrize("text,command", ADDRESSED)
def test_wake_word_detected(text, command):
    m = match_wake(text)
    assert m.matched
    assert m.command == command


@pytest.mark.parametrize("text", RANDOM_SPEECH)
def test_random_speech_does_not_wake(text):
    assert not match_wake(text).matched
