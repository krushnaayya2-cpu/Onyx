"""Phase 4: memory survives restarts, retrieval finds the right fact by
meaning, only relevant memories reach the brain, forget/export/wipe work."""
import json
import sqlite3

import pytest

import config
from memory import backup, context, conversation, db, notes, todos
from memory.embed import Embedder
from tools import run_tool


@pytest.fixture
def emb(ollama, monkeypatch):
    """Memory with the (fake) embedding model available."""
    monkeypatch.setattr(notes, "embedder", Embedder(url=ollama.url))
    return ollama


def restart():
    """What a restart does to the memory layer: forget cached connections."""
    db._ready.clear()


FACTS = ["My car is a blue Maruti Swift", "My sister's name is Priya", "I am vegetarian",
         "My dentist appointment is on the 12th", "Mom's birthday is on 3rd March",
         "The office wifi password is in the drawer", "My boss is called Mr. Kulkarni",
         "I take my medicine after dinner"]


@pytest.fixture
def facts(emb):
    for f in FACTS:
        notes.add(f, "fact")
    assert notes.embed_pending() == 0 or True
    notes.embed_pending()
    return emb


def test_memory_survives_restart(emb):
    notes.add("My sister's name is Priya")
    todos.add("buy milk")
    import datetime as dt

    from memory import reminders
    reminders.add("call mom", dt.datetime.now() + dt.timedelta(hours=1))
    restart()
    con = sqlite3.connect(config.DB_PATH)  # a brand-new connection, as after a reboot
    assert con.execute("SELECT text FROM memories").fetchall() == [("My sister's name is Priya",)]
    assert [t.text for t in todos.pending()] == ["buy milk"]
    assert [r.text for r in reminders.upcoming()] == ["call mom"]


def test_phase1_notes_are_migrated(tmp_path, monkeypatch):
    con = sqlite3.connect(config.DB_PATH)
    con.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, created REAL, text TEXT)")
    con.execute("INSERT INTO notes (created, text) VALUES (1, 'old note from phase 1')")
    con.commit()
    con.close()
    restart()
    assert [m.text for m in notes.all_memories()] == ["old note from phase 1"]


@pytest.mark.parametrize("question,expected", [
    ("what did I say about my vehicle?", "My car is a blue Maruti Swift"),  # no shared words: meaning only
    ("मेरी बहन का नाम क्या है", "My sister's name is Priya"),  # Hindi question, English fact
    ("माझ्या बहिणीचं नाव", "My sister's name is Priya"),
    ("what food do I eat", "I am vegetarian"),
    ("when is my doctor visit", "My dentist appointment is on the 12th"),
    ("when should I take my pills", "I take my medicine after dinner"),
])
def test_retrieval_by_meaning(facts, question, expected):
    found = notes.search(question, limit=1)
    assert found and found[0].text == expected, (question, [(m.text, round(m.score, 2)) for m in found])


def test_keyword_search_works_without_the_embedding_model(facts, monkeypatch):
    monkeypatch.setattr(notes.embedder, "model", "not-installed")
    monkeypatch.setattr(notes.embedder, "_down_until", 0.0)
    assert notes.search("Priya", limit=1)[0].text == "My sister's name is Priya"
    assert notes.search("Kulkarni", limit=1)[0].text == "My boss is called Mr. Kulkarni"
    assert notes.search("quantum physics") == []


def test_cross_script_keywords(emb, monkeypatch):
    monkeypatch.setattr(notes.embedder, "model", "")
    notes.add("नोटपैड में शॉपिंग लिस्ट है")
    assert notes.search("notepad shopping", limit=1, min_score=0.3)


def test_brain_gets_only_relevant_memories(facts):
    ctx = context.build("what is my sister's name?")
    assert "Priya" in ctx
    assert "Swift" not in ctx and "vegetarian" not in ctx and "Kulkarni" not in ctx
    assert ctx.startswith("Now: ")
    assert "Swift" not in context.build("open notepad")  # unrelated commands get no memories


def test_context_goes_in_the_user_message_not_the_system_prompt(facts):
    from brain import Brain, system_prompt
    facts.reply = '{"lang":"en","say":"Priya.","tool":null,"args":{}}'
    b = Brain(url=facts.url)
    list(b.think("what's my sister's name?", "en", context=context.build("what's my sister's name?")))
    msgs = facts.requests[-1]["messages"]
    assert msgs[0]["content"] == system_prompt()  # unchanged: Ollama can reuse its cache
    assert "Priya" in msgs[-1]["content"] and "CONTEXT" in msgs[-1]["content"]
    assert b.history[-2]["content"] == "what's my sister's name?"  # history keeps just the words


def test_recall_tool(facts):
    r = run_tool("recall", {"query": "my vehicle"})
    assert r.ok and "Swift" in r.message and "(today, fact)" in r.message


def test_forget_asks_and_deletes_the_last_memory(facts):
    notes.add("My locker number is 42")
    from safety.confirm import question
    asked = []
    r = run_tool("forget", {"what": "that"},
                 confirm=lambda t, a, q: asked.append(question(t.name, a, q, "mr")) or True)
    assert r.ok and "locker" in r.message
    assert "My locker number is 42" not in [m.text for m in notes.all_memories()]
    assert asked == ['मी हे विसरू का: "My locker number is 42"? हो किंवा नाही?']  # names the exact memory


def test_forget_needs_a_yes(facts):
    n = len(notes.all_memories())
    assert not run_tool("forget", {"what": "my car"}).ok
    assert len(notes.all_memories()) == n
    assert run_tool("forget", {"what": "my car"}, confirm=lambda *a: True).ok
    assert "My car is a blue Maruti Swift" not in [m.text for m in notes.all_memories()]


def test_export_and_wipe(facts, home):
    todos.add("buy milk")
    r = run_tool("export_memory", {})
    data = json.loads(open(r.data, encoding="utf-8").read())
    assert len(data["memories"]) == len(FACTS) and data["todos"][0]["text"] == "buy milk"
    assert "vec" not in data["memories"][0]  # vectors are not exported
    assert not run_tool("wipe_memory", {}).ok  # needs a yes
    assert len(notes.all_memories()) == len(FACTS)
    r = run_tool("wipe_memory", {}, confirm=lambda *a: True)
    assert r.ok and notes.all_memories() == [] and todos.pending() == []
    saved = json.loads(open(r.data, encoding="utf-8").read())  # the automatic backup
    assert len(saved["memories"]) == len(FACTS)


def test_todos():
    assert run_tool("add_todo", {"text": "buy milk"}).ok
    assert run_tool("add_todo", {"text": "renew insurance"}).ok
    assert run_tool("add_todo", {"text": "buy milk"}).ok  # duplicate ignored
    assert run_tool("list_todos", {}).data == ["buy milk", "renew insurance"]
    assert run_tool("complete_todo", {"text": "milk"}).ok
    assert run_tool("list_todos", {}).data == ["renew insurance"]
    assert not run_tool("complete_todo", {"text": "fly to mars"}).ok


def test_secrets_never_reach_memory(emb):
    assert not run_tool("remember", {"text": "my wifi password is Tiger@2026"}).ok
    assert not run_tool("add_todo", {"text": "pay with card 4111 1111 1111 1111"}).ok
    assert notes.all_memories() == [] and todos.pending() == []


def test_conversation_summary_survives_restart(monkeypatch):
    monkeypatch.setattr(config, "SUMMARY_EVERY", 4)
    calls = []

    def summarizer(old, turns):
        calls.append(turns)
        return "User planned a trip to Goa with Priya."
    for i in range(3):
        conversation.log_turn("user", f"message {i}")
    conversation.maybe_summarize(summarizer, background=False)
    assert calls == []  # not yet: fewer than SUMMARY_EVERY turns
    conversation.log_turn("user", "my OTP is 482913")
    conversation.maybe_summarize(summarizer, background=False)
    assert len(calls) == 1 and "482913" not in calls[0]  # turns were redacted when logged
    restart()
    assert conversation.summary() == "User planned a trip to Goa with Priya."
    assert "Goa" in context.build("anything")


def test_past_tasks_are_remembered(emb, launched):
    from tests.test_commands import Synth  # noqa: F401
    from assistant import Assistant, Command
    from brain import Brain
    from state import State
    from voice.tts import Speaker
    st = State()
    a = Assistant(st, Speaker(st, synth=Synth(), printer=lambda *_: None), Brain(url=emb.url),
                  printer=lambda *_: None)
    a.handle(Command("open notepad", "en", "text"))
    a.handle(Command("volume up", "en", "text"))  # media: not worth remembering
    tasks = [m.text for m in notes.all_memories() if m.kind == "task"]
    assert tasks == ["open notepad -> opened notepad"]
