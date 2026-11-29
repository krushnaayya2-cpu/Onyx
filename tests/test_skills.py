"""Phase 7: skills. Acceptance: a task done once is done faster the second
time, by replaying the saved skill instead of asking the model to plan."""
import json
import threading
import time

import pytest

from assistant import Assistant, Command
from brain import Brain
from skills import learn as skill_learn
from skills import match, runner, store
from skills.learn import Run, Step
from state import State
from tests.test_commands import Synth
from tools.registry import ToolResult
from voice.tts import Speaker


def J(**k):
    return json.dumps({"lang": "en", "say": "", "tool": None, "args": {}, "more": False, **k})


@pytest.fixture
def onyx(ollama, launched, home):
    (home / "Documents" / "Resume 2026.pdf").write_bytes(b"%PDF")
    (home / "Documents" / "Cover letter.docx").write_bytes(b"PK")
    st = State()
    synth = Synth()
    a = Assistant(st, Speaker(st, synth=synth, printer=lambda *_: None), Brain(url=ollama.url),
                  printer=lambda *_: None)

    def say(text, lang="en", replies=None, answer=None):
        if replies is not None:
            ollama.replies = list(replies)
        if answer is not None:
            def respond():
                a.expecting_answer.wait(10)
                a.submit(answer)
            threading.Thread(target=respond, daemon=True).start()
        start, asked = len(synth.spoken), len(ollama.requests)
        t0 = time.monotonic()
        a.handle(Command(text, lang, "voice"))
        took = time.monotonic() - t0
        a.speaker.wait(10)
        return [s for s, _ in synth.spoken[start:]], len(ollama.requests) - asked, took
    return type("Onyx", (), dict(say=staticmethod(say), a=a, ollama=ollama, launched=launched, home=home))


OPEN_RESUME = [J(tool="find_files", args={"name": "resume"}, more=True),
               J(tool="open_file", args={"path": "~/Documents/Resume 2026.pdf"}, say="Opening your resume.")]


def test_a_multi_step_task_is_saved_as_a_readable_skill(onyx):
    said, calls, _ = onyx.say("open my resume", replies=OPEN_RESUME)
    assert said == ["Opening your resume."] and calls == 2
    [skill] = store.load_all()
    data = json.loads(open(skill.file, encoding="utf-8").read())
    assert data["triggers"] == ["open my {name}"] and data["params"] == ["name"]
    assert data["steps"] == [{"tool": "find_files", "args": {"name": "{name}"}},
                             {"tool": "open_file", "args": {"path": "{step1}"}}]
    assert data["examples"] == ["open my resume"] and data["languages"] == ["en"]
    assert "find_files → open_file" in data["description"]


def test_acceptance_second_time_is_faster_and_needs_no_planning(onyx):
    onyx.ollama.delay = 0.4  # each model call takes time, as on a real PC
    said1, calls1, first = onyx.say("open my resume", replies=OPEN_RESUME)
    said2, calls2, second = onyx.say("open my resume", replies=[])
    path = str(onyx.home / "Documents" / "Resume 2026.pdf")
    assert onyx.launched == [path, path]  # same result both times
    assert calls1 == 2 and calls2 == 0  # the second time the model wasn't asked at all
    assert second < first / 4, (first, second)
    assert said2 == ["Opening your resume."]
    [skill] = store.load_all()
    assert skill.stats["uses"] == 1 and skill.stats["successes"] == 1
    assert skill.stats["learned_seconds"] >= 0.8 and skill.stats["replay_seconds"] < 0.2


def test_the_skill_works_for_a_new_parameter(onyx):
    onyx.say("open my resume", replies=OPEN_RESUME)
    said, calls, _ = onyx.say("open my cover letter", replies=[])
    assert calls == 0 and onyx.launched[-1].endswith("Cover letter.docx")
    assert said == ["Done."]  # the first time's sentence was about the resume, so not reused


def test_a_failed_step_is_recovered_and_the_skill_updated(onyx):
    onyx.say("open my resume", replies=OPEN_RESUME)
    (onyx.home / "Documents" / "Resume 2026.pdf").unlink()
    (onyx.home / "Documents" / "CV 2026.pdf").write_bytes(b"%PDF")
    recovery = [J(tool="find_files", args={"name": "CV"}, more=True),
                J(tool="open_file", args={"path": "~/Documents/CV 2026.pdf"}, say="Your resume is called CV 2026.")]
    said, calls, _ = onyx.say("open my resume", replies=recovery)
    assert onyx.launched[-1].endswith("CV 2026.pdf") and said == ["Your resume is called CV 2026."]
    assert "A saved way of doing this failed at step 2" in onyx.ollama.requests[-2]["messages"][-1]["content"]
    [skill] = store.load_all()
    assert skill.stats["failures"] == 1
    assert {"tool": "find_files", "args": {"name": "CV"}} in skill.steps  # what worked is kept
    said, calls, _ = onyx.say("open my resume", replies=[])
    assert calls == 0 and onyx.launched[-1].endswith("CV 2026.pdf")  # and used next time


def test_replayed_steps_still_ask_before_risky_actions(onyx, monkeypatch):
    import tools.files
    binned = []
    monkeypatch.setattr(tools.files, "recycler", binned.append)
    (onyx.home / "Documents" / "old notes.txt").write_text("x")
    replies = [J(tool="find_files", args={"name": "old notes"}, more=True),
               J(tool="delete_file", args={"path": "~/Documents/old notes.txt"}, say="Deleted.")]
    onyx.say("delete my old notes", replies=replies, answer="yes")
    assert len(binned) == 1
    said, calls, _ = onyx.say("delete my old notes", replies=[], answer="no")
    assert len(binned) == 1 and calls == 0  # asked again, "no" was respected, no recovery attempt
    assert any("Recycle Bin" in s for s in said) and said[-1] == "Okay, I won't."


def test_show_forget_and_do_it_differently(onyx):
    onyx.say("open my resume", replies=OPEN_RESUME)
    said, calls, _ = onyx.say("show my skills")
    assert said == ["I've learned 1 skills: open my resume."] and calls == 0
    said, _, _ = onyx.say("मेरी स्किल्स दिखाओ", "hi")
    assert said[0].startswith("मैंने 1 स्किल्स सीखी हैं")

    said, _, _ = onyx.say("पुढच्या वेळी वेगळ्या पद्धतीने कर", "mr")
    assert said == ["ठीक आहे, पुढच्या वेळी वेगळ्या पद्धतीने करेन."]
    assert store.load_all()[0].retired
    different = [J(tool="open_file", args={"path": "~/Documents"}, more=True),
                 J(tool="open_file", args={"path": "~/Documents/Resume 2026.pdf"}, say="Opened it from the folder.")]
    said, calls, _ = onyx.say("open my resume", replies=different)
    assert calls == 2  # planned afresh
    assert "The user asked for a different way" in onyx.ollama.requests[-2]["messages"][-1]["content"]
    [skill] = store.load_all()
    assert not skill.retired and skill.steps[0]["args"] == {"path": "~/Documents"}  # replaced

    said, _, _ = onyx.say("forget that skill", answer="yes")
    assert any('forget how to "open my resume"' in s for s in said)
    assert store.load_all() == []


@pytest.mark.parametrize("run", [
    Run("open notepad", "en", [Step("open_app", {"name": "notepad"}, True)], True),  # one step
    Run("open my resume", "en", [Step("find_files", {"name": "resume"}, True),
                                 Step("open_file", {"path": "x"}, False)], False),  # didn't succeed
    Run("save my wifi password is Tiger@2026", "en", [Step("remember", {"text": "wifi password is Tiger@2026"}, True),
                                                      Step("get_time", {}, True)], True),  # secret
])
def test_what_is_not_learned(run):
    assert skill_learn.learn(run) is None
    assert store.load_all() == []


def test_whole_command_is_never_a_parameter():
    run = Run("resume", "en", [Step("find_files", {"name": "resume"}, True, data=["/a/resume.pdf"]),
                               Step("open_file", {"path": "/a/resume.pdf"}, True)], True)
    s = skill_learn.generalise(run)
    assert s.triggers == ["resume"] and s.params == []  # exact repeat only


def test_browser_steps_are_saved_by_element_name_not_number(monkeypatch):
    run = Run("apply for the onyx job", "en", [
        Step("browser_open", {"site": "jobs.example.com"}, True),
        Step("browser_click", {"ref": 12}, True, element="Submit application")], True)
    s = skill_learn.generalise(run)
    assert s.steps[1] == {"tool": "browser_click", "args": {"element": "Submit application"}}
    monkeypatch.setattr(runner, "find_element", lambda name: 7 if name == "Submit application" else None)
    calls = []
    rep = runner.replay(s, {}, lambda tool, args: calls.append((tool, args)) or ToolResult(True, "ok"))
    assert rep.ok and calls[1] == ("browser_click", {"ref": 7})  # today's number for the same button


def test_trigger_matching(onyx):
    onyx.say("open my resume", replies=OPEN_RESUME)
    assert match.find("Open my resume!")[1] == {"name": "resume"}
    assert match.find("open my tax file for 2025")[1] == {"name": "tax file for 2025"}
    assert match.find("open notepad") is None and match.find("please open my resume now") is None


def test_hand_edited_or_broken_skill_files_dont_crash(onyx):
    onyx.say("open my resume", replies=OPEN_RESUME)
    (store.folder() / "broken.json").write_text("{not json", encoding="utf-8")
    assert len(store.load_all()) == 1
