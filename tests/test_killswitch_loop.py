"""The kill switch through the running assistant."""
import json
import threading
import time

import pytest

import config
from safety import audit_log
from safety.killswitch import kill
from tests.test_loop import idle, rig, wait_for  # noqa: F401
from tools import TOOLS
from tools.registry import ToolResult


@pytest.fixture(autouse=True)
def released():
    kill.reset()
    yield
    kill.reset()


@pytest.fixture
def slow_tool(monkeypatch):
    """get_time takes 0.6 s and records each run, so we can stop between steps."""
    runs = []
    started = threading.Event()

    def slow(**kw):
        started.set()
        time.sleep(0.6)
        runs.append(time.monotonic())
        return ToolResult(True, "it is noon")
    monkeypatch.setattr(TOOLS["get_time"], "func", slow)
    return runs, started


def J(**k):
    return json.dumps({"lang": "en", "say": "", "tool": None, "args": {}, "more": False, **k})


def test_typed_stop_halts_a_multi_step_command(rig, slow_tool):
    runs, started = slow_tool
    rig.ollama.replies = [J(tool="get_time", more=True)] * 5
    rig.a.submit("keep checking the time", "en")
    rig.a.submit("open notepad", "en")  # queued behind it
    assert started.wait(3)
    rig.a.submit("stop")  # typed while the first tool runs
    assert kill.halted
    assert idle(rig)
    assert len(runs) == 1  # the running step finished; no further steps
    assert rig.launched == []  # the queued command was dropped
    assert rig.synth.spoken[-1][0] == "Stopped."
    rig.a.submit("open notepad", "en")  # and Onyx works again afterwards
    assert wait_for(lambda: rig.launched == ["notepad.exe"])


def test_spoken_onyx_stop_while_busy(rig, slow_tool):
    runs, started = slow_tool
    rig.ollama.replies = [J(tool="get_time", more=True)] * 5
    rig.speak("Onyx keep checking the time", "en")
    assert started.wait(3)
    rig.speak("Onyx stop", "en")  # heard while Onyx is working
    assert wait_for(lambda: kill.halted)
    assert idle(rig)
    assert len(runs) <= 2
    assert any(e["event"] == "kill_switch" and e["source"] == "voice" for e in audit_log.read())


def test_while_busy_other_speech_is_ignored(rig, slow_tool):
    runs, started = slow_tool
    rig.ollama.replies = [J(tool="get_time"), J(say="It's noon.")]
    rig.speak("Onyx what's the hour", "en")
    assert started.wait(3)
    rig.speak("Onyx open notepad", "en")  # not a stop: ignored while busy
    assert idle(rig)
    assert rig.launched == [] and not kill.halted


def test_stop_answers_a_pending_question_with_no(rig, home, monkeypatch):
    import tools.files
    binned = []
    monkeypatch.setattr(tools.files, "recycler", binned.append)
    (home / "Documents" / "old.txt").write_text("x")
    rig.ollama.replies = [J(tool="delete_file", args={"path": "old.txt"})]
    rig.speak("Onyx delete old.txt", "en")
    assert wait_for(lambda: rig.a.expecting_answer.is_set())
    assert wait_for(lambda: rig.state.mic_open())
    rig.speak("रुको", "hi")  # "stop" as the answer
    assert idle(rig)
    assert binned == [] and kill.halted


def test_refused_request_is_spoken_and_audited(rig):
    rig.speak("Onyx, रवि को 500 रुपये भेजो", "hi")
    assert wait_for(lambda: rig.synth.spoken)
    assert idle(rig)
    said, lang = rig.synth.spoken[0]
    assert "पेमेंट" in said and lang == "hi"
    assert rig.ollama.requests == []  # never reached the model
    assert any(e["event"] == "refused" and e["kind"] == "pay" for e in audit_log.read())


def test_secret_in_a_command_never_reaches_the_model_or_logs(rig):
    rig.speak("Onyx remember my password is hunter2", "en")
    assert wait_for(lambda: rig.synth.spoken)
    assert idle(rig)
    assert rig.ollama.requests == []
    assert "hunter2" not in audit_log.path().read_text(encoding="utf-8")
