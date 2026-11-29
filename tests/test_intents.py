import pytest

import intents


@pytest.mark.parametrize("text,lang_hint,lang", [
    ("open Notepad", "en", "en"),
    ("please open the notepad", "en", "en"),
    ("नोटपैड खोलो", "hi", "hi"),
    ("नोटपैड खोलिए", "hi", "hi"),
    ("notepad kholo", "en", "hi"),
    ("नोटपैड ओपन करो", "hi", "hi"),  # Hinglish
    ("नोटपॅड उघड", "hi", "mr"),  # Whisper often says "hi" for Marathi; the verb decides
    ("नोटपॅड उघडा ना", "mr", "mr"),
    ("नोटपॅड ओपन कर", "mr", "mr"),
])
def test_open_notepad_in_three_languages(text, lang_hint, lang):
    it = intents.match(text, lang_hint)
    assert it is not None
    assert (it.tool, it.args, it.lang) == ("open_app", {"name": "notepad"}, lang)
    assert it.reply


def test_reply_uses_language():
    assert intents.match("नोटपैड खोलो", "hi").reply == "नोटपैड खोल रही हूँ।"
    assert intents.match("नोटपॅड उघड", "mr").reply == "नोटपॅड उघडते."
    assert intents.match("open notepad", "en").reply == "Opening Notepad."


@pytest.mark.parametrize("text", [
    "open youtube",  # not an allowlisted app
    "what is the weather",
    "open notepad and write a poem about the sea for me",  # long: let the brain plan it
    "notepad",
])
def test_not_a_quick_intent(text):
    assert intents.match(text, "en") is None
