import json

import pytest

import brain
from brain import Brain, BrainError, StreamParser, parse_reply, partial_string


def stream(text, size):
    p = StreamParser()
    out = []
    for i in range(0, len(text), size):
        out += p.feed(text[i:i + size])
    return p, out


@pytest.mark.parametrize("size", [1, 2, 3, 5, 8, 50, 1000])
def test_sentences_stream_at_any_chunk_size(size):
    text = json.dumps({"lang": "hi", "say": "नोटपैड खोल रही हूँ। और कुछ? Ok \"quoted\" done.",
                       "tool": "open_app", "args": {"name": "notepad"}}, ensure_ascii=size % 2 == 0)
    p, out = stream(text, size)
    assert " ".join(out) == "नोटपैड खोल रही हूँ। और कुछ? Ok \"quoted\" done."
    assert out[0] == "नोटपैड खोल रही हूँ।"
    assert p.lang == "hi"
    r = p.finish()
    assert (r.tool, r.args, r.lang) == ("open_app", {"name": "notepad"}, "hi")


def test_first_sentence_is_available_before_json_ends():
    p = StreamParser()
    assert p.feed('{"lang":"en","say":"Opening Notepad. Then') == ["Opening Notepad."]
    assert p.feed(' more') == []
    assert p.feed('."') == ["Then more."]


def test_partial_string_waits_on_split_escapes():
    assert partial_string('{"say": "a\\', "say") == ("a", False)
    assert partial_string('{"say": "a\\u09', "say") == ("a", False)
    assert partial_string('{"say": "a\\u0915"', "say") == ("aक", True)
    assert partial_string('{"x": 1}', "say") == (None, False)


def test_parse_reply_variants():
    assert parse_reply('{"say":"hi","tool":"null","args":[]}').tool is None
    r = parse_reply('Sure! {"say": "ok", "tool": "remember", "args": {"text": "x"}} hope that helps')
    assert (r.say, r.tool) == ("ok", "remember")
    assert parse_reply("just text").say == "just text"
    assert parse_reply("").say == ""


def test_brain_streams_from_ollama(ollama):
    ollama.reply = '{"lang": "en", "say": "Opening Notepad. Done.", "tool": "open_app", "args": {"name": "notepad"}}'
    b = Brain(url=ollama.url)
    b.check()
    events = list(b.think("open notepad"))
    assert events[:2] == [("sentence", ("Opening Notepad.", "en")), ("sentence", ("Done.", "en"))]
    kind, reply = events[-1]
    assert kind == "reply" and reply.tool == "open_app" and reply.args == {"name": "notepad"}
    req = ollama.requests[-1]
    assert req["stream"] is True and req["format"] == "json" and req["keep_alive"]
    assert "open_app" in req["messages"][0]["content"]


def test_brain_keeps_short_history(ollama):
    b = Brain(url=ollama.url)
    for i in range(20):
        list(b.think(f"msg {i}"))
    assert len(b.history) == 2 * brain.config.HISTORY_TURNS


def test_brain_handles_non_json_reply(ollama):
    ollama.reply = "I am not JSON."
    events = list(Brain(url=ollama.url).think("hi"))
    assert ("sentence", ("I am not JSON.", None)) in events


def test_ollama_down_is_a_clear_error():
    b = Brain(url="http://127.0.0.1:9")  # nothing listens here
    with pytest.raises(BrainError) as e:
        b.check()
    assert e.value.code == "ollama_down"
    with pytest.raises(BrainError) as e:
        list(b.think("hi"))
    assert e.value.code == "ollama_down" and "not running" in str(e.value)


def test_missing_model_is_a_clear_error(ollama):
    ollama.models = ["llama3:8b"]
    b = Brain(url=ollama.url)
    with pytest.raises(BrainError) as e:
        b.check()
    assert e.value.code == "no_model" and "ollama pull" in str(e.value)
    with pytest.raises(BrainError) as e:
        list(b.think("hi"))
    assert e.value.code == "no_model"
