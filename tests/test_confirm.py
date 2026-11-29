"""Risky actions never run without a clear spoken yes."""
import threading
import time

import pytest

from safety.confirm import is_yes
from tools import TOOLS, run_tool


@pytest.mark.parametrize("text", ["yes", "Yes, go ahead.", "haan", "हाँ", "हां कर दो", "होय", "हो", "ok", "sure",
                                  "ji haan", "theek hai", "do it"])
def test_clear_yes(text):
    assert is_yes(text)


@pytest.mark.parametrize("text", [None, "", "no", "nahi", "नहीं", "नको", "nako", "yes no", "haan nahi",
                                  "don't", "do not", "wait", "mat karo", "umm", "what?", "maybe",
                                  "yes but first tell me what is inside the file and then we will see"])
def test_anything_else_is_no(text):
    assert not is_yes(text)


RISKY = {"delete_file": {"path": "x.txt"}, "sleep_pc": {}, "wifi": {"action": "off"},
         "click_on": {"target": "Submit"}}


@pytest.mark.parametrize("name", list(RISKY))
def test_risky_tools_cannot_run_unconfirmed(name, monkeypatch, win):
    ran = []
    t = TOOLS[name]
    monkeypatch.setattr(t, "func", lambda **kw: ran.append(kw))
    import config
    monkeypatch.setattr(config, "SCREEN_CLICK_CONFIRM", True)
    for confirm in (None, lambda *a: False):
        r = run_tool(name, RISKY[name], confirm=confirm)
        assert not r.ok and "cancelled" in r.message
    assert ran == []


def test_every_confirm_tool_has_spoken_questions():
    from safety.confirm import BROWSER_CLICK, QUESTIONS
    for lang in ("en", "hi", "mr"):
        assert lang in BROWSER_CLICK  # browser_click's question reads back the filled form
    for name, t in TOOLS.items():
        if t.confirm and name != "browser_click":
            for lang in ("en", "hi", "mr"):
                assert name in QUESTIONS and lang in QUESTIONS[name], name


# --- through the assistant, by voice --------------------------------------------

from tests.test_loop import rig, wait_for, idle  # noqa: E402,F401  (reuse the voice rig)


@pytest.fixture
def doc(home):
    p = home / "Documents" / "old notes.txt"
    p.write_text("x")
    return p


def _delete_reply():
    return ('{"lang": "hi", "say": "", "tool": "delete_file", "args": {"path": "old notes.txt"}, "more": false}')


@pytest.mark.parametrize("answer,deleted", [("हाँ", True), ("nahi", False), ("नको", False)])
def test_spoken_confirmation(rig, doc, monkeypatch, answer, deleted):
    import tools.files
    binned = []
    monkeypatch.setattr(tools.files, "recycler", binned.append)
    rig.ollama.replies = [_delete_reply(), '{"lang":"hi","say":"हो गया।","tool":null,"args":{}}']
    rig.speak("ओनिक्स पुरानी नोट्स फाइल डिलीट करो", "hi")
    assert wait_for(lambda: rig.a.expecting_answer.is_set())
    assert wait_for(lambda: any("रीसायकल" in s for s, _ in rig.synth.spoken))  # asked in Hindi
    assert wait_for(lambda: rig.state.mic_open())
    rig.speak(answer, "hi")  # no wake word needed for the answer
    assert idle(rig)
    assert (binned == [doc]) is deleted


def test_silence_means_no(rig, doc, monkeypatch):
    import config
    import tools.files
    monkeypatch.setattr(config, "CONFIRM_TIMEOUT", 0.5)
    binned = []
    monkeypatch.setattr(tools.files, "recycler", binned.append)
    rig.ollama.replies = [_delete_reply()]
    rig.speak("Onyx delete old notes", "en")
    assert wait_for(lambda: rig.a.expecting_answer.is_set())
    assert idle(rig)
    assert binned == [] and doc.exists()
    assert any("won't" in s or "नहीं करूँगी" in s for s, _ in rig.synth.spoken)


def test_typed_yes_works_too(rig, doc, monkeypatch):
    import tools.files
    binned = []
    monkeypatch.setattr(tools.files, "recycler", binned.append)
    rig.ollama.replies = [_delete_reply(), '{"lang":"en","say":"Done.","tool":null,"args":{}}']
    rig.a.submit("delete old notes")
    assert wait_for(lambda: rig.a.expecting_answer.is_set())
    rig.a.submit("yes")
    assert wait_for(lambda: binned == [doc])
