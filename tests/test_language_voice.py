"""Phase 8: language per sentence, speakable replies, offline voice, interrupting
Onyx while it speaks, and Whisper's Marathi re-check."""
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

import config
from safety.killswitch import kill
from state import State
from voice import language
from voice.speakable import make_speakable
from voice.tts import ChainSynth, Speaker, TTSError


@pytest.fixture(autouse=True)
def released():
    kill.reset()
    yield
    kill.reset()


# --- language per sentence ------------------------------------------------------------

@pytest.mark.parametrize("text,hint,want", [
    ("open notepad", None, "en"),
    ("नोटपॅड उघड", "hi", "mr"),  # Whisper said Hindi; the verb is Marathi
    ("मला उद्या सकाळी लवकर उठायचं आहे", "hi", "mr"),
    ("मुझे कल सुबह जल्दी उठना है", "mr", "hi"),
    ("kal subah 7 baje yaad dilana", "en", "hi"),  # Hinglish -> Hindi
    ("udya sakali 7 vajta uthav", "en", "mr"),  # Marathi in Latin letters
    ("Onyx, notepad open karo please", "en", "hi"),
    ("what's the weather in Pune today", "hi", "en"),
    ("मेरा laptop slow चल रहा है, क्या करूँ?", "hi", "hi"),  # mixed scripts
    ("माझा laptop slow झाला आहे, काय करू?", "hi", "mr"),
    ("Open Chrome. फिर YouTube पर गाना चलाओ।", "en", "hi"),  # two sentences, two languages: majority
    ("मी ठीक आहे. आणि तू?", "hi", "mr"),
])
def test_language_detection(text, hint, want):
    assert language.detect(text, hint) == want


def test_sentences_are_split_in_both_scripts():
    assert language.sentences("One. दो। तीन? Four!") == ["One.", "दो।", "तीन?", "Four!"]


# --- what gets said -------------------------------------------------------------------

def test_code_and_urls_are_never_read_aloud():
    said = make_speakable("Here it is:\n```python\nprint('hi')\n```\nDocs at https://docs.python.org/3/ ok.", "en")
    assert "print" not in said and "http" not in said and "docs.python" not in said
    assert said.endswith("The code is on screen.")
    assert make_speakable("कोड यह है: ```x = 1```", "hi").endswith("कोड स्क्रीन पर है।")


def test_long_lists_are_summarised():
    text = "Your to-dos:\n- milk\n- bread\n- eggs\n- rice\n- dal"
    assert make_speakable(text, "en") == "Your to-dos: milk, bread, eggs, and 2 more."
    assert make_speakable(text, "mr").endswith("आणि आणखी 2.")


def test_markdown_emoji_and_length(monkeypatch):
    assert make_speakable("**Great** news 🎉 — it's *done*!", "en") == "Great news — it's done!"
    monkeypatch.setattr(config, "SPEAK_MAX_CHARS", 60)
    long = "First sentence is here. Second sentence is here. Third sentence is here. Fourth one."
    said = make_speakable(long, "en")
    assert said.startswith("First sentence is here.") and said.endswith("I've put the rest on screen.")
    assert "Fourth" not in said


class Rec:
    def __init__(self):
        self.calls = []

    def synthesize(self, text, lang):
        self.calls.append((text, lang))
        return np.zeros(240, np.int16), 24000


class Out:
    def __init__(self, seconds=0.0):
        self.seconds, self.stopped_early = seconds, False

    def play(self, pcm, sr, on_level, stop):
        end = time.monotonic() + self.seconds
        while time.monotonic() < end:
            if stop.is_set():
                self.stopped_early = True
                return
            time.sleep(0.01)


def test_each_sentence_gets_its_own_languages_voice():
    rec = Rec()
    sp = Speaker(State(), synth=rec, out=Out(), printer=lambda *_: None)
    sp.say("पुणे महाराष्ट्र में है। Pune is a big city in Maharashtra.", "hi")
    sp.say("नमस्ते, कैसे हैं आप?", "hi")
    assert sp.wait(3)
    assert rec.calls == [("पुणे महाराष्ट्र में है।", "hi"), ("Pune is a big city in Maharashtra.", "en"),
                         ("नमस्ते, कैसे हैं आप?", "hi")]


# --- offline voice ----------------------------------------------------------------------

class Failing:
    def __init__(self):
        self.calls = 0

    def synthesize(self, text, lang):
        self.calls += 1
        raise TTSError("Cannot connect to host speech.platform.bing.com")


def test_offline_voice_takes_over_and_online_is_retried(monkeypatch):
    online, offline = Failing(), Rec()
    chain = ChainSynth(online=online, offline=[offline])
    monkeypatch.setattr(config, "OFFLINE_RETRY_SECONDS", 0.2)
    chain.synthesize("one", "hi")
    chain.synthesize("two", "hi")
    assert online.calls == 1 and [t for t, _ in offline.calls] == ["one", "two"]  # no 15 s waits per sentence
    time.sleep(0.25)
    chain.synthesize("three", "hi")
    assert online.calls == 2  # tried again after the retry window


def test_no_voice_at_all_shows_text():
    printed = []
    sp = Speaker(State(), synth=ChainSynth(online=Failing(), offline=[Failing()]), out=Out(),
                 printer=printed.append)
    sp.say("Hello there.", "en")
    assert sp.wait(3) and printed == ["Onyx: Hello there."] and sp.failures == 1


def test_piper_voice(monkeypatch, tmp_path):
    import sys

    from voice.offline_tts import PiperSynth
    (tmp_path / "hi_IN-rohan-medium.onnx").write_bytes(b"x")
    monkeypatch.setattr(config, "PIPER_DIR", tmp_path)
    loaded = []

    class FakeVoice:
        @staticmethod
        def load(path):
            loaded.append(path)
            return FakeVoice()

        def synthesize(self, text):
            yield SimpleNamespace(audio_int16_array=np.ones(100, np.int16), sample_rate=22050)
            yield SimpleNamespace(audio_int16_array=np.ones(50, np.int16), sample_rate=22050)
    monkeypatch.setitem(sys.modules, "piper", SimpleNamespace(PiperVoice=FakeVoice))
    p = PiperSynth()
    pcm, sr = p.synthesize("नमस्ते", "mr")  # Marathi uses the Hindi voice unless a Marathi one is set
    assert len(pcm) == 150 and sr == 22050 and loaded[0].endswith("hi_IN-rohan-medium.onnx")
    p.synthesize("फिर से", "hi")
    assert len(loaded) == 1  # loaded once, reused
    with pytest.raises(TTSError):
        p.synthesize("hello", "en")  # English voice not downloaded


# --- interrupting Onyx while it speaks ----------------------------------------------------

FRAME = int(config.SAMPLE_RATE * config.FRAME_MS / 1000)


@pytest.fixture
def speaking(ollama):
    from assistant import Assistant
    from brain import Brain
    from tests.test_loop import ScriptedSTT
    from voice.mic import Microphone
    st = State()
    out = Out(seconds=3.0)  # a long reply
    sp = Speaker(st, synth=Rec(), out=out, printer=lambda *_: None)
    mic = Microphone(st)
    mic.start = lambda: None
    stt = ScriptedSTT()
    a = Assistant(st, sp, Brain(url=ollama.url), transcriber=stt, mic=mic, printer=lambda *_: None)
    rng = np.random.default_rng(3)
    quiet = lambda n: [rng.normal(0, 0.002, FRAME).astype(np.float32) for _ in range(n)]  # noqa: E731
    for f in quiet(60):
        mic._callback(f.reshape(-1, 1), FRAME, None, None)
    threading.Thread(target=a.voice_loop, daemon=True).start()
    assert a.voice_ready.wait(5)

    def talk(text, amp=0.3):
        stt.script.append((text, "en"))
        t = np.arange(FRAME) / config.SAMPLE_RATE
        for f in [(amp * np.sin(2 * np.pi * 200 * t)).astype(np.float32)] * 25 + quiet(20):
            mic._callback(f.reshape(-1, 1), FRAME, None, None)
    yield SimpleNamespace(a=a, sp=sp, out=out, talk=talk, stt=stt, st=st)
    st.quit()


def _wait(cond, t=3.0):
    end = time.monotonic() + t
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.mark.parametrize("said", ["Onyx stop", "ओनिक्स रुको", "ओनिक्स थांब", "hey onyx, stop it"])
def test_saying_onyx_stop_interrupts_speech(speaking, said):
    speaking.sp.say("This is a long answer that goes on and on.", "en")
    assert _wait(lambda: speaking.st.speaking)
    t0 = time.monotonic()
    speaking.talk(said)  # spoken over Onyx's voice
    assert _wait(lambda: kill.halted, 2.5)
    assert _wait(lambda: not speaking.st.speaking, 1.0)
    assert speaking.out.stopped_early and time.monotonic() - t0 < 2.0


@pytest.mark.parametrize("said", ["I'll stop by the shop later", "stop", "the bus stop is near"])
def test_other_speech_during_a_reply_does_not_interrupt(speaking, said):
    speaking.sp.say("This is a long answer that goes on and on.", "en")
    assert _wait(lambda: speaking.st.speaking)
    speaking.talk(said)  # e.g. Onyx's own voice coming back through the mic
    assert _wait(lambda: speaking.stt.calls >= 1, 2.5)
    time.sleep(0.2)
    assert not kill.halted


def test_quiet_echo_is_not_even_transcribed(speaking):
    speaking.sp.say("This is a long answer.", "en")
    assert _wait(lambda: speaking.st.speaking)
    speaking.talk("Onyx stop", amp=0.004)  # just above room noise: below the barge-in threshold
    time.sleep(0.6)
    assert speaking.stt.calls == 0 and not kill.halted


# --- Whisper ------------------------------------------------------------------------------

class FakeWhisper:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, language=None, **kw):
        self.calls.append(language)
        text = {None: "मला उद्या सकाळी उठव आहे", "mr": "मला उद्या सकाळी सात वाजता उठव"}[language]
        info = SimpleNamespace(language="hi", language_probability=0.7, all_language_probs=[("hi", 0.7)])
        return [SimpleNamespace(text=text)], info


def test_marathi_heard_as_hindi_is_transcribed_again_as_marathi():
    from voice.stt import Transcriber
    t = Transcriber()
    t.model = FakeWhisper()
    tr = t.transcribe(np.zeros(16000, np.float32))
    assert t.model.calls == [None, "mr"] and tr.lang == "mr" and "सात वाजता" in tr.text


def test_whisper_hint_and_model_choice(monkeypatch):
    from voice import stt
    monkeypatch.setattr(config, "WHISPER_EXTRA_WORDS", ["Kulkarni", "Hinjewadi"])
    hint = stt.build_hint()
    assert "Onyx" in hint and "notepad" in hint and "Hinjewadi" in hint and len(hint) <= 600
    monkeypatch.setattr(config, "WHISPER_MODEL", "auto")
    assert stt.model_name("cuda") == "large-v3-turbo" and stt.model_name("cpu") == "small"
    monkeypatch.setattr(config, "WHISPER_MODEL", "medium")
    assert stt.model_name("cpu") == "medium"


def test_commands_use_the_language_of_their_words(ollama):
    from assistant import Assistant, Command
    from brain import Brain
    st = State()
    a = Assistant(st, Speaker(st, synth=Rec(), out=Out(), printer=lambda *_: None), Brain(url=ollama.url),
                  printer=lambda *_: None)
    ollama.reply = '{"lang": "mr", "say": "ठीक आहे.", "tool": null, "args": {}}'
    a.handle(Command("मला एक छान गोष्ट सांग ना आज", "hi", "voice"))  # Whisper said Hindi
    assert "(detected language: mr)" in ollama.requests[-1]["messages"][-1]["content"]
