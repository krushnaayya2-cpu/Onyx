"""End-to-end: mic frames -> VAD -> wake word -> think -> tool -> speak -> orb states.

Only the hardware/network edges are fake: Whisper (scripted transcripts),
the audio device, edge-tts and Ollama (a local HTTP server).
"""
import threading
import time

import numpy as np
import pytest

import config
from assistant import Assistant
from brain import Brain
from state import State
from voice.mic import Microphone
from voice.stt import Transcript
from voice.tts import Speaker

FRAME = int(config.SAMPLE_RATE * config.FRAME_MS / 1000)
rng = np.random.default_rng(1)


class RecordingState(State):
    def __init__(self):
        super().__init__()
        self.modes = []

    def set_mode(self, mode):
        if not self.modes or self.modes[-1] != mode:
            self.modes.append(mode)
        super().set_mode(mode)


class ScriptedSTT:
    def __init__(self):
        self.script = []  # (text, lang) per utterance
        self.calls = 0

    def transcribe(self, audio, language=None):
        self.calls += 1
        text, lang = self.script.pop(0) if self.script else ("", "en")
        return Transcript(text, lang, 0.9, 0.01)


class FakeSynth:
    def __init__(self):
        self.spoken = []  # (text, lang)

    def synthesize(self, text, lang):
        self.spoken.append((text, lang))
        return np.zeros(2400, dtype=np.int16), 24000


class FakeOut:
    def __init__(self, state):
        self.state = state
        self.mic_open_during_play = []

    def play(self, pcm, sr, on_level, stop):
        for _ in range(5):
            on_level(0.1)
            self.mic_open_during_play.append(self.state.mic_open())
            time.sleep(0.01)


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def rig(ollama, launched, monkeypatch):
    monkeypatch.setattr(config, "ECHO_TAIL_SECONDS", 0.05)
    monkeypatch.setattr(config, "CALIBRATE_SECONDS", 0.3)
    st = RecordingState()
    synth, out = FakeSynth(), None
    out = FakeOut(st)
    speaker = Speaker(st, synth=synth, out=out, printer=lambda *_: None)
    mic = Microphone(st)
    mic.start = lambda: None  # no real device; frames are pushed by the test
    stt = ScriptedSTT()
    a = Assistant(st, speaker, Brain(url=ollama.url), transcriber=stt, mic=mic, printer=lambda *_: None)

    def push(frames):
        for f in frames:
            mic._callback(f.reshape(-1, 1), FRAME, None, None)  # the real audio callback

    def quiet(seconds):
        push([rng.normal(0, 0.002, FRAME).astype(np.float32) for _ in range(int(seconds * 1000 / config.FRAME_MS))])

    def speak(text, lang, seconds=0.6):
        """The user says something: a burst of 'speech' and then silence."""
        stt.script.append((text, lang))
        t = np.arange(FRAME) / config.SAMPLE_RATE
        push([(0.2 * np.sin(2 * np.pi * 200 * t)).astype(np.float32) for _ in range(int(seconds * 1000 / config.FRAME_MS))])
        quiet(config.SILENCE_SECONDS + 0.2)

    quiet(config.CALIBRATE_SECONDS + 0.2)  # what calibration will hear
    threading.Thread(target=a.worker_loop, daemon=True).start()
    threading.Thread(target=a.voice_loop, daemon=True).start()
    r = type("Rig", (), dict(state=st, synth=synth, out=out, stt=stt, a=a, mic=mic, push=push,
                             speak=staticmethod(speak), quiet=staticmethod(quiet), ollama=ollama,
                             launched=launched))
    assert a.voice_ready.wait(5)  # calibration done
    yield r
    st.quit()


def idle(r):
    return wait_for(lambda: not r.a.busy.is_set() and r.state.mode == "idle" and r.state.mic_open())


@pytest.mark.parametrize("heard,lang,reply", [
    ("Onyx, open Notepad.", "en", "Opening Notepad."),
    ("ओनिक्स, नोटपैड खोलो।", "hi", "नोटपैड खोल रही हूँ।"),
    ("ओनिक्स नोटपॅड उघड", "hi", "नोटपॅड उघडते."),  # Whisper said "hi"; Marathi verb wins
])
def test_onyx_open_notepad_three_languages(rig, heard, lang, reply):
    rig.speak(heard, lang)
    assert wait_for(lambda: rig.launched == ["notepad.exe"])
    assert idle(rig)
    expected_voice_lang = "mr" if "उघड" in heard else lang
    assert rig.synth.spoken == [(reply, expected_voice_lang)]
    # The orb went through every state in order.
    m = rig.state.modes
    for a, b in [("listening", "thinking"), ("thinking", "speaking"), ("speaking", "idle")]:
        assert m.index(a) < m.index(b, m.index(a)), m
    assert rig.ollama.requests == []  # quick intent: no model round trip


def test_bare_wake_word_then_command(rig):
    rig.speak("Onyx.", "en")
    assert wait_for(lambda: rig.state.mode == "listening")
    rig.speak("open calculator", "en")
    assert wait_for(lambda: rig.launched == ["calc.exe"])
    assert idle(rig)


def test_random_speech_does_nothing(rig):
    for text in ["my onyx ring is nice", "open notepad", "one more thing"]:
        rig.speak(text, "en")
    assert wait_for(lambda: rig.stt.calls == 3)
    time.sleep(0.2)
    assert rig.launched == [] and rig.synth.spoken == [] and rig.ollama.requests == []
    assert rig.state.mode == "idle"


def test_brain_reply_streams_and_runs_tool(rig):
    rig.ollama.reply = ('{"lang": "en", "say": "Sure, I will remember that. Anything else?", '
                        '"tool": "remember", "args": {"text": "dentist on Friday"}}')
    rig.speak("Onyx please keep in mind that my dentist is on Friday", "en")
    assert wait_for(lambda: len(rig.synth.spoken) == 2)
    assert idle(rig)
    assert [s for s, _ in rig.synth.spoken] == ["Sure, I will remember that.", "Anything else?"]
    from memory import notes
    assert [m.text for m in notes.all_memories()] == ["dentist on Friday"]


def test_no_echo_mic_is_deaf_while_speaking(rig):
    rig.speak("Onyx, open Notepad.", "en")
    assert idle(rig)
    assert rig.out.mic_open_during_play and not any(rig.out.mic_open_during_play)
    # Audio arriving while Onyx talks is dropped at the source.
    rig.state.speaking = True
    before = rig.mic.q.qsize()
    rig.quiet(0.5)
    assert rig.mic.q.qsize() == before
    rig.state.speaking = False


def test_ollama_down_is_spoken_and_loop_survives(rig, monkeypatch):
    rig.a.brain.url = "http://127.0.0.1:9"
    rig.speak("Onyx tell me a joke", "en")
    assert wait_for(lambda: rig.synth.spoken)
    assert "Ollama" in rig.synth.spoken[0][0]
    assert idle(rig)
    rig.speak("Onyx open notepad", "en")  # still works afterwards
    assert wait_for(lambda: rig.launched == ["notepad.exe"])


def test_typed_command_fallback(rig):
    rig.a.submit("onyx नोटपैड खोलो")  # typed, with or without the wake word
    assert wait_for(lambda: rig.launched == ["notepad.exe"])
    rig.a.submit("open paint")
    assert wait_for(lambda: rig.launched == ["notepad.exe", "mspaint.exe"])


def test_paused_ignores_voice(rig):
    rig.state.paused = True
    rig.speak("Onyx open notepad", "en")
    time.sleep(0.3)
    assert rig.stt.calls == 0 and rig.launched == []
