"""Phase 6: the AI manager.

Acceptance: different spoken tasks route to different models; when a model
fails (simulated), the next one answers. The real Anthropic, OpenAI and Google
SDKs run against a local fake of their APIs (tests/fake_clouds.py).
"""
import json
import shutil
from pathlib import Path

import pytest

import config
from ai_manager import ask, privacy, prompts, usage
from ai_manager.base import Attachment, ProviderError
from ai_manager.router import classify, route_for, run
from tests.fake_clouds import FakeClouds

SITE = Path(__file__).with_name("site")


@pytest.fixture
def clouds(ollama, home, monkeypatch):
    c = FakeClouds()
    monkeypatch.setattr(config, "AI_BASE_URLS", {"anthropic": c.url, "openai": c.url + "/v1", "gemini": c.url})
    for k, v in [("ANTHROPIC_API_KEY", "sk-ant-test"), ("OPENAI_API_KEY", "sk-test"), ("GEMINI_API_KEY", "g-test")]:
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(config, "OLLAMA_URL", ollama.url)
    monkeypatch.setattr(config, "AI_MONTHLY_BUDGET_USD", 5.0)
    ollama.reply = "The local model's answer.\nSPOKEN: Local says hello."
    c.ollama = ollama
    c.home = home
    yield c
    c.close()


def served_by(c):
    return [p for p, *_ in c.requests]


# --- classification ---------------------------------------------------------------

@pytest.mark.parametrize("text,kind", [
    ("write a python function to remove duplicate photos", "code"),
    ("why does my script throw a KeyError", "code"),
    ("नोटपैड के लिए एक स्क्रिप्ट बनाओ", "code"),
    ("should I buy or lease a car? think it through", "reasoning"),
    ("compare SIP and fixed deposit for 5 years", "reasoning"),
    ("मला नोकरी बदलावी का, विचार करून सांग", "reasoning"),
    ("draft an email to my landlord about the leaking tap", "writing"),
    ("बॉस को छुट्टी के लिए पत्र लिखो", "writing"),
    ("what is the capital of Australia", "simple"),
])
def test_classify(text, kind):
    assert classify(text, []) == kind


def test_classify_by_files():
    img = Attachment("a.png", "image/png", b"x")
    big = Attachment("book.txt", "text/plain", b"", "x" * 50_000)
    pdf = Attachment("r.pdf", "application/pdf", b"%PDF", "short", 20)
    assert classify("what's this?", [img]) == "vision"
    assert classify("summarise it", [big]) == "long"
    assert classify("summarise it", [pdf]) == "long"


def test_routes_come_from_config(monkeypatch):
    assert route_for("code")[0] == "claude" and route_for("long")[0] == "gemini-pro"
    assert route_for("code", "gemini")[0] == "gemini-flash"  # the user named a model: it goes first
    monkeypatch.setitem(config.AI_ROUTES, "code", ["gpt"])
    assert route_for("code") == ["gpt", "local"]  # the local model is always the last resort


# --- acceptance: three spoken tasks, three models -----------------------------------------

def _assistant(clouds):
    from assistant import Assistant
    from brain import Brain
    from state import State
    from tests.test_commands import Synth
    from voice.tts import Speaker
    st = State()
    synth = Synth()
    a = Assistant(st, Speaker(st, synth=synth, printer=lambda *_: None), Brain(url=clouds.ollama.url),
                  printer=lambda *_: None)
    return a, synth


def _say(a, synth, text, lang="en", brain=None, ollama=None):
    from assistant import Command
    if brain is not None:
        ollama.replies = [brain]
    start = len(synth.spoken)
    a.handle(Command(text, lang, "voice"))
    a.speaker.wait(10)
    return [s for s, _ in synth.spoken[start:]]


def J(**k):
    return json.dumps({"lang": "en", "say": "", "tool": None, "args": {}, "more": False, **k})


def test_acceptance_three_tasks_three_models(clouds):
    a, synth = _assistant(clouds)
    shutil.copy(SITE / "report.pdf", clouds.home / "Documents" / "report.pdf")
    clouds.reply["anthropic"] = "```python\ndef dedupe(folder): ...\n```\nSPOKEN: I wrote a dedupe function for you."
    clouds.reply["openai"] = "Leasing costs more over 5 years...\nSPOKEN: Buying is better if you keep the car 5 years."
    clouds.reply["gemini"] = "Revenue grew every quarter...\nSPOKEN: The report says revenue grew every quarter."

    said = _say(a, synth, "write a python function that removes duplicate photos",
                brain=J(tool="ask_ai", args={"task": "write a python function that removes duplicate photos"}),
                ollama=clouds.ollama)
    assert served_by(clouds) == ["anthropic"]
    assert said[0] == "One moment, I'm asking a bigger model."
    assert said[-1].startswith("I wrote a dedupe function for you. I've saved the full answer in Documents")

    said = _say(a, synth, "should I buy or lease a car? think it through",
                brain=J(tool="ask_ai", args={"task": "should I buy or lease a car? think it through"}),
                ollama=clouds.ollama)
    assert served_by(clouds)[-1] == "openai" and said[-1] == "Buying is better if you keep the car 5 years."

    said = _say(a, synth, "summarise report.pdf",
                brain=J(tool="ask_ai", args={"task": "summarise this report", "files": ["report.pdf"]}),
                ollama=clouds.ollama)
    assert served_by(clouds)[-1] == "gemini"
    assert clouds.requests[-1][1].endswith("gemini-3.1-pro-preview:generateContent")  # the long-context Pro model
    assert said[-1] == "The report says revenue grew every quarter."

    a_simple = run("what is the capital of Australia")
    assert a_simple.route == "local" and served_by(clouds) == ["anthropic", "openai", "gemini"]  # no cloud call

    saved = list((clouds.home / "Documents" / "Onyx answers").glob("*.md"))
    assert any("def dedupe" in p.read_text(encoding="utf-8") for p in saved)  # the full answer, for reading


# --- fallback ----------------------------------------------------------------------------

def test_fallback_when_claude_fails(clouds):
    clouds.fail["anthropic"] = 529  # overloaded
    ans = run("write a python script to rename my photos by date")
    assert ans.route == "gpt" and ans.tried[0][0] == "claude"
    assert served_by(clouds)[0] == "anthropic" and served_by(clouds)[-1] == "openai"
    from tools.ai import spoken_reply
    data = {"spoken": ans.spoken, "route": ans.route, "tried": ans.tried, "saved_to": None}
    assert spoken_reply(data, "en") == "Claude wasn't available, so ChatGPT answered. GPT says hello."
    assert spoken_reply(data, "hi").startswith("Claude उपलब्ध नहीं था, इसलिए ChatGPT ने जवाब दिया।")


def test_fallback_on_refusal_missing_key_and_all_clouds_down(clouds, monkeypatch):
    clouds.refuse.add("anthropic")
    assert run("write python code to parse a csv").route == "gpt"
    monkeypatch.delenv("OPENAI_API_KEY")
    clouds.requests.clear()
    assert run("write python code to parse a csv").route == "gemini-pro"
    assert "openai" not in served_by(clouds)  # no key: not even tried over the network
    clouds.fail.update({"gemini": 503})
    ans = run("write python code to parse a csv")
    assert ans.route == "local" and [r for r, _ in ans.tried] == ["claude", "gpt", "gemini-pro"]


def test_nothing_can_answer(clouds, monkeypatch):
    monkeypatch.setattr(config, "OLLAMA_URL", "http://127.0.0.1:9")
    clouds.fail.update({"anthropic": 500, "openai": 500, "gemini": 500})
    with pytest.raises(ProviderError) as e:
        run("write python code")
    assert "no model could answer" in str(e.value)


# --- naming a model ------------------------------------------------------------------------

@pytest.mark.parametrize("said,provider,lang", [
    ("ask Gemini what the tallest mountain in India is", "gemini", "en"),
    ("ask claude to explain black holes simply", "anthropic", "en"),
    ("क्लॉड से पूछो कि ब्लैक होल क्या है", "anthropic", "hi"),
    ("ChatGPTला विचार पुण्यात कुठे फिरायला जावं", "openai", "mr"),
    ("जेमिनी से पूछो आज का मौसम कैसा रहेगा", "gemini", "hi"),
])
def test_named_model_quick_intent(clouds, said, provider, lang):
    import intents
    it = intents.match(said, "hi")
    assert it and it.tool == "ask_ai" and it.lang == lang
    a, synth = _assistant(clouds)
    out = _say(a, synth, said, lang)
    assert served_by(clouds) == [provider]
    assert out[-1].endswith("says hello.")
    assert clouds.ollama.requests == []  # no local-model round trip for the routing


# --- privacy ------------------------------------------------------------------------------

def test_private_files_never_reach_the_cloud(clouds, tmp_path):
    docs = clouds.home / "Documents"
    (docs / "Private").mkdir()
    (docs / "Private" / "salary.txt").write_text("My salary is 12 lakh.")
    (docs / "confidential plan.txt").write_text("Plan for the startup.")
    (docs / "Medical").mkdir()
    (docs / "Medical" / ".private").write_text("")
    (docs / "Medical" / "report.txt").write_text("Blood test normal.")
    (docs / "wifi.txt").write_text("office wifi password is Tiger@2026")
    (docs / "notes.txt").write_text("Nothing secret here.")
    for f in ["Private/salary.txt", "confidential plan.txt", "Medical/report.txt", "wifi.txt"]:
        ans = run("summarise this", model="claude", files=[str(docs / f)])
        assert ans.route == "local" and ans.private, f
    assert served_by(clouds) == []
    run("summarise this", model="claude", files=[str(docs / "notes.txt")])
    assert served_by(clouds) == ["anthropic"]  # ordinary files may go
    privacy.mark(str(docs / "notes.txt"))  # "Onyx, mark notes.txt as private"
    assert run("summarise this", model="claude", files=[str(docs / "notes.txt")]).route == "local"


def test_personal_memories_stay_local_unless_allowed(clouds, monkeypatch):
    ctx = "You remember: My sister's name is Priya"
    run("write a birthday poem", context=ctx)
    body = clouds.bodies("anthropic")[-1]
    assert "Priya" not in json.dumps(body)
    monkeypatch.setattr(config, "AI_SHARE_MEMORY", True)
    run("write a birthday poem", context=ctx)
    assert "Priya" in json.dumps(clouds.bodies("anthropic")[-1])


def test_secrets_in_a_request_are_blocked_before_any_model(clouds):
    from tools import run_tool
    r = run_tool("ask_ai", {"task": "my password is hunter2, is it strong?"}, confirm=lambda *a: True)
    assert not r.ok and r.message.startswith("blocked")
    assert served_by(clouds) == [] and clouds.ollama.requests == []


# --- prompts, requests, cost ---------------------------------------------------------------

def test_prompt_is_written_for_the_model(clouds):
    from safety import context
    context.set_command("x", "voice", "mr")
    from tools import run_tool
    run_tool("ask_ai", {"task": "write a python function to add GST to a price"})
    body = clouds.bodies("anthropic")[-1]
    assert "expert software engineer" in body["system"]
    assert "SPOKEN:" in body["system"] and "Marathi" in body["system"]
    assert body["messages"][0]["content"][-1]["text"] == "Task: write a python function to add GST to a price"
    assert body["model"] == "claude-opus-5-5" and body["output_config"] == {"effort": "high"}
    assert body["fallbacks"] == "default"  # Anthropic re-runs a safety-declined request on its fallback model
    hdrs = [h for p, _, h, _ in clouds.requests if p == "anthropic"][-1]
    assert hdrs.get("anthropic-beta") == "server-side-fallback-2026-07-01"


def test_files_are_sent_in_each_providers_format(clouds, home):
    shutil.copy(SITE / "report.pdf", home / "Documents" / "report.pdf")
    pdf = str(home / "Documents" / "report.pdf")
    for model, prov in [("claude", "anthropic"), ("gpt", "openai"), ("gemini", "gemini")]:
        run("what does this report say", model=model, files=[pdf])
    c = clouds.bodies("anthropic")[-1]["messages"][0]["content"][0]
    assert c["type"] == "document" and c["source"]["media_type"] == "application/pdf"
    o = clouds.bodies("openai")[-1]["input"][0]["content"][0]
    assert o["type"] == "input_file" and o["file_data"].startswith("data:application/pdf;base64,")
    g = clouds.bodies("gemini")[-1]["contents"][0]["parts"][0]
    mime = lambda part: part["inlineData"].get("mimeType") or part["inlineData"].get("mime_type")  # noqa: E731
    assert mime(g) == "application/pdf"


def test_screen_question_goes_to_a_vision_model(clouds, monkeypatch):
    from PIL import Image

    from tools import system
    monkeypatch.setattr(system, "grabber", lambda: Image.new("RGB", (64, 48), "white"))
    ans = run("what is this error on my screen", files=["screen"])
    assert ans.kind == "vision" and ans.route == "gemini-flash"
    part = clouds.bodies("gemini")[-1]["contents"][0]["parts"][0]
    assert (part["inlineData"].get("mimeType") or part["inlineData"].get("mime_type")) == "image/png"


def test_usage_and_cost_are_tracked(clouds):
    clouds.usage = (1_000_000, 100_000)  # a big request, to make the arithmetic obvious
    run("write python code to sort a list")  # Claude Opus 5.5: $4/M in, $20/M out
    rep = usage.report()
    row = rep["models"]["claude"]
    assert row == {"model": "claude-opus-5-5", "calls": 1, "input_tokens": 1_000_000, "output_tokens": 100_000,
                   "cost": 6.0}
    assert rep["spent"] == 6.0
    saved = json.loads((config.DATA_DIR / "ai_usage.json").read_text())
    assert list(saved) == [rep["month"]]  # one file, keyed by month


def test_monthly_budget_stops_cloud_calls(clouds, monkeypatch):
    monkeypatch.setattr(config, "AI_MONTHLY_BUDGET_USD", 0.01)
    ans = run("write python code to sort a list")
    assert ans.route == "local" and served_by(clouds) == []
    assert all(why == "monthly AI budget reached" for _, why in ans.tried)


def test_budget_warning_once(clouds, monkeypatch):
    monkeypatch.setattr(config, "AI_MONTHLY_BUDGET_USD", 1.0)
    monkeypatch.setattr(usage, "_warned", set())
    clouds.usage = (100_000, 20_000)  # $0.80 on Claude
    from tools import run_tool
    from tools.ai import spoken_reply
    r = run_tool("ask_ai", {"task": "write python code to sort a list"})
    assert spoken_reply(r.data, "en").endswith("you've used most of this month's AI budget.")
    assert "budget" not in spoken_reply(r.data, "en")  # said once


def test_usage_tool(clouds):
    from tools import run_tool
    run("write python code to sort a list")
    r = run_tool("ai_usage", {})
    assert r.ok and "claude: 1 calls" in r.message and "of $5.00 used" in r.message


def test_spoken_line_parsing():
    assert prompts.split_spoken("Long answer.\n\n**SPOKEN:** Short one.") == ("Long answer.", "Short one.")
    assert prompts.split_spoken("No marker here.") == ("No marker here.", "")


def test_simple_interface(clouds):
    assert ask("write python code to sort a list", model="auto") == "Claude's answer."
    assert ask("hello", model="local") == "The local model's answer."


def test_folders_above_home_dont_make_everything_private(tmp_path, monkeypatch):
    from tools import paths
    home = tmp_path / "Personal backups" / "asha"  # "Personal" is above the user's folder
    (home / "Documents").mkdir(parents=True)
    f = home / "Documents" / "notes.txt"
    f.write_text("hello")
    monkeypatch.setattr(paths, "home", lambda: home)
    assert not privacy.path_is_private(str(f))
    (home / "Documents" / "Personal").mkdir()
    g = home / "Documents" / "Personal" / "diary.txt"
    g.write_text("dear diary")
    assert privacy.path_is_private(str(g))  # inside the user's folders, the name counts
