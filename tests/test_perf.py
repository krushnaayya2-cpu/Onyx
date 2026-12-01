"""Laptop optimisations: settings fitted to the hardware, background talk
handled by the small wake-check model only, the brain's context window and
warm-up, the vision model released early, the orb's frame rate."""
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

import config
from perf import hardware
from perf.hardware import Hardware


@pytest.mark.parametrize("hw,tier,whisper,gate,fps_idle", [
    (Hardware(8, 4), "low", "small", "tiny", 8),  # 8 GB laptop
    (Hardware(16, 4), "mid", "small", "tiny", 12),  # 16 GB, 4 cores, no NVIDIA
    (Hardware(16, 8, "RTX 4050 Laptop GPU", 6), "mid", "small", "", 12),  # (8-bit; see the 3050 Ti test)  # small laptop GPU: leave it to the brain
    (Hardware(32, 8, "RTX 4080", 12), "high", "large-v3-turbo", "", 12),
])
def test_settings_fit_the_hardware(monkeypatch, hw, tier, whisper, gate, fps_idle):
    for k in ("WHISPER_MODEL", "WHISPER_THREADS", "WAKE_GATE_MODEL", "OLLAMA_NUM_CTX", "ORB_FPS", "ORB_FPS_IDLE"):
        monkeypatch.setattr(config, k, "auto")
    hardware.apply(hw)
    assert hw.tier == tier
    assert (config.WHISPER_MODEL, config.WAKE_GATE_MODEL, config.ORB_FPS_IDLE) == (whisper, gate, fps_idle)
    assert config.WHISPER_THREADS == min(8, hw.cores) and config.OLLAMA_NUM_CTX == 8192


def test_your_own_values_are_never_overridden(monkeypatch):
    monkeypatch.setattr(config, "WHISPER_MODEL", "medium")
    monkeypatch.setattr(config, "ORB_FPS", 60)
    hardware.apply(Hardware(8, 2))
    assert config.WHISPER_MODEL == "medium" and config.ORB_FPS == 60


def test_detects_this_machine():
    hw = hardware.detect()
    assert hw.ram_gb > 0.5 and hw.cores >= 1
    assert "GB RAM" in hw.describe()


def test_advice(monkeypatch):
    monkeypatch.setattr(config, "OLLAMA_MODEL", "qwen2.5:3b")
    assert any("qwen2.5:7b" in t for t in hardware.advice(Hardware(16, 8)))  # CPU only: smarter but slower
    assert any("qwen2.5:7b" in t for t in hardware.advice(Hardware(32, 8, "RTX 4070", 8)))
    assert not any("7b" in t for t in hardware.advice(Hardware(8, 4)))


# --- background talk costs only the small model -------------------------------------------

class GateSTT:
    """A transcriber with a cheap wake check, counting how often each model runs."""

    def __init__(self):
        self.script = []
        self.gate_calls = self.full_calls = 0

    def quick_text(self, audio):
        self.gate_calls += 1
        return self.script[0][0] if self.script else ""

    def transcribe(self, audio, language=None):
        from voice.stt import Transcript
        self.full_calls += 1
        text, lang = self.script.pop(0) if self.script else ("", "en")
        return Transcript(text, lang, 0.9, 0.01)


@pytest.fixture
def ears(ollama, launched):
    from assistant import Assistant
    from brain import Brain
    from state import State
    from tests.test_commands import Synth
    from voice.mic import Microphone
    from voice.tts import Speaker
    st = State()
    mic = Microphone(st)
    mic.start = lambda: None
    stt = GateSTT()
    a = Assistant(st, Speaker(st, synth=Synth(), printer=lambda *_: None), Brain(url=ollama.url),
                  transcriber=stt, mic=mic, printer=lambda *_: None)
    frame = int(config.SAMPLE_RATE * config.FRAME_MS / 1000)
    rng = np.random.default_rng(5)
    quiet = lambda n: [rng.normal(0, 0.002, frame).astype(np.float32) for _ in range(n)]  # noqa: E731
    for f in quiet(60):
        mic._callback(f.reshape(-1, 1), frame, None, None)
    threading.Thread(target=a.worker_loop, daemon=True).start()
    threading.Thread(target=a.voice_loop, daemon=True).start()
    assert a.voice_ready.wait(5)
    t = np.arange(frame) / config.SAMPLE_RATE

    def speak(text):
        stt.script.append((text, "en"))
        for f in [(0.2 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)] * 25 + quiet(30):
            mic._callback(f.reshape(-1, 1), frame, None, None)
    yield SimpleNamespace(a=a, stt=stt, speak=speak, launched=launched, st=st)
    st.quit()


def _wait(cond, t=3.0):
    end = time.monotonic() + t
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_background_talk_never_wakes_the_big_model(ears):
    for chatter in ["and then the match went into extra time", "मैंने कल बाजार से सब्जी ली",
                    "only one more episode tonight", "phonics class starts at nine"]:
        ears.speak(chatter)
        assert _wait(lambda: ears.stt.gate_calls >= 1)
        ears.stt.script.clear()
    time.sleep(0.3)
    assert ears.stt.gate_calls == 4 and ears.stt.full_calls == 0  # only the cheap check ran
    assert ears.launched == []


def test_onyx_still_works_through_the_check(ears):
    ears.speak("Onyx, open notepad")
    assert _wait(lambda: ears.launched == ["notepad.exe"])
    assert ears.stt.gate_calls == 1 and ears.stt.full_calls == 1


def test_gate_is_forgiving_but_full_check_is_strict():
    from voice.wake import match_wake, might_be_wake
    for heard in ["Onix open notepad", "Oniks", "On X open", "ओनिक्स नोटपैड खोलो", "Annex open notepad"]:
        assert might_be_wake(heard), heard  # tiny may mishear; let the full model decide
    assert not match_wake("Annex open notepad").matched
    for chatter in ["and then the match", "only one more", "phonics class", "मैंने कल बाजार से"]:
        assert not might_be_wake(chatter), chatter


def test_no_gate_on_a_gpu():
    from voice.stt import gate_model_name
    assert gate_model_name("cuda") == "" and gate_model_name("cpu") == "tiny"


# --- the brain and the vision model ------------------------------------------------------------

def test_brain_requests_set_the_context_window_and_warm_up_caches_instructions(ollama, monkeypatch):
    from brain import Brain, system_prompt
    monkeypatch.setattr(config, "OLLAMA_NUM_CTX", 8192)
    b = Brain(url=ollama.url)
    b.warm_up()
    warm = ollama.requests[-1]
    assert warm["messages"][0]["content"] == system_prompt()  # the long part, processed before you speak
    assert warm["options"]["num_ctx"] == 8192 and warm["options"]["num_predict"] == 1
    list(b.think("hello"))
    assert ollama.requests[-1]["options"]["num_ctx"] == 8192
    assert ollama.requests[-1]["messages"][0]["content"] == warm["messages"][0]["content"]  # same prefix: cache hit


def test_prompt_fits_the_context_window():
    from brain import system_prompt
    assert len(system_prompt()) / 3 < 8192 * 0.6  # leaves room for the conversation and the reply


def test_vision_model_is_released_soon(ollama, monkeypatch):
    from PIL import Image

    from tools import run_tool, system
    monkeypatch.setattr(config, "OLLAMA_URL", ollama.url)
    monkeypatch.setattr(config, "VISION_MODEL", config.OLLAMA_MODEL)
    monkeypatch.setattr(system, "grabber", lambda: Image.new("RGB", (100, 80)))
    ollama.reply = "A blank screen."
    run_tool("describe_screen", {})
    assert ollama.requests[-1]["keep_alive"] == "2m"


# --- the orb ---------------------------------------------------------------------------------

def test_orb_slows_down_when_idle_and_on_low_battery(monkeypatch):
    import orb as orb_mod
    from state import State
    o = orb_mod.Orb.__new__(orb_mod.Orb)  # no window needed to test the timing rule
    o.state = State()
    o._fps, o._fps_idle, o._power_check, o._saving = 30, 12, time.monotonic(), False
    assert o._interval() == 83  # idle: 12 fps
    o.state.set_mode("speaking")
    assert o._interval() == 33  # busy: 30 fps
    monkeypatch.setattr("perf.hardware.saving_power", lambda hw=None: True)
    o._power_check = 0
    assert o._interval() == 66  # unplugged and low: half


def test_summary_waits_until_you_are_quiet(ollama, monkeypatch):
    from assistant import Assistant, Command
    from brain import Brain
    from memory import conversation
    from state import State
    from tests.test_commands import Synth
    from voice.tts import Speaker
    monkeypatch.setattr(config, "SUMMARY_EVERY", 2)
    monkeypatch.setattr(config, "SUMMARY_IDLE_SECONDS", 0.6)
    import threading
    monkeypatch.setattr(conversation, "_busy", threading.Lock())  # not one a summary from another test holds
    calls = []
    st = State()
    a = Assistant(st, Speaker(st, synth=Synth(), printer=lambda *_: None), Brain(url=ollama.url),
                  printer=lambda *_: None)
    monkeypatch.setattr(a.brain, "summarize", lambda old, turns: calls.append(time.monotonic()) or "summary")
    for text in ["what is the time", "what is the time", "what is the time"]:
        a._said = ["It's noon."]
        a._log_conversation(Command(text, "en", "voice"))
        time.sleep(0.3)  # talking again before the quiet period ends
    assert calls == []  # nothing in between commands
    deadline = time.monotonic() + 10  # Windows CI runners can be slow to start timer threads
    while not calls and time.monotonic() < deadline:
        time.sleep(0.05)
    time.sleep(0.3)
    assert len(calls) == 1 and conversation.summary() == "summary"  # once, after the quiet


# --- your laptop: 16 GB RAM, i7-12700H (14 cores), RTX 3050 Ti Laptop (4 GB) -------------------------
LAPTOP = Hardware(15.7, 14, "NVIDIA GeForce RTX 3050 Ti Laptop GPU", 4.0)


def test_rtx_3050_ti_laptop_plan(monkeypatch):
    for k in ("WHISPER_MODEL", "WHISPER_COMPUTE", "WHISPER_THREADS", "WAKE_GATE_MODEL", "ORB_FPS_IDLE"):
        monkeypatch.setattr(config, k, "auto")
    monkeypatch.setattr(config, "OLLAMA_MODEL", "qwen2.5:3b")
    hardware.apply(LAPTOP)
    assert LAPTOP.tier == "mid"
    # the brain keeps the GPU; Whisper small in 8-bit beside it; no wake check needed on a GPU
    assert (config.WHISPER_MODEL, config.WHISPER_COMPUTE, config.WAKE_GATE_MODEL) == ("small", "int8_float16", "")
    assert config.WHISPER_THREADS == 8
    tips = " ".join(hardware.advice(LAPTOP))
    assert "7b" not in tips  # 7b doesn't fit in 4 GB: it would run mostly on the CPU
    monkeypatch.setattr(config, "OLLAMA_MODEL", "qwen2.5:7b")
    assert "qwen2.5:3b fits entirely" in " ".join(hardware.advice(LAPTOP))


class _FakeWhisper:
    made = []

    def __init__(self, name, device="cpu", compute_type="int8", **_):
        self.name, self.device = name, device
        _FakeWhisper.made.append((name, device, compute_type))

    def transcribe(self, audio, **_):
        if self.device == "cuda" and len(audio) > 16000:
            raise RuntimeError("CUDA failed with error out of memory")
        info = type("I", (), {"language": "en", "language_probability": 1.0, "all_language_probs": []})()
        return iter([type("S", (), {"text": f"open notepad ({self.name}/{self.device})"})()]), info


def test_gpu_out_of_memory_falls_back_to_cpu_with_wake_check(monkeypatch):
    import sys
    import types
    from voice import stt
    for k in ("WHISPER_MODEL", "WHISPER_COMPUTE", "WAKE_GATE_MODEL"):
        monkeypatch.setattr(config, k, "auto")
    monkeypatch.setattr(hardware, "applied", set())
    hardware.apply(LAPTOP)
    _FakeWhisper.made = []
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=_FakeWhisper))
    monkeypatch.setattr(stt, "pick_device", lambda: ("cuda", config.WHISPER_COMPUTE))
    monkeypatch.setattr(stt, "build_hint", lambda: "Onyx")
    t = stt.Transcriber()
    t.load()
    assert t.device == "cuda" and t.gate is None
    assert _FakeWhisper.made == [("small", "cuda", "int8_float16")]
    # e.g. the screen-reading model filled the GPU: the next command still works, on the CPU
    r = t.transcribe(np.zeros(16000 * 2, dtype=np.float32))
    assert "small/cpu" in r.text and t.device == "cpu"
    assert t.gate is not None and t.gate.name == "tiny"  # background talk is cheap again


def test_broken_cuda_at_start_uses_cpu_small_not_turbo(monkeypatch):
    import sys
    import types
    from voice import stt

    class NoCuda(_FakeWhisper):
        def __init__(self, name, device="cpu", **kw):
            if device == "cuda":
                raise RuntimeError("Library cublas64_12.dll is not found")
            super().__init__(name, device, **kw)

    for k in ("WHISPER_MODEL", "WHISPER_COMPUTE", "WAKE_GATE_MODEL"):
        monkeypatch.setattr(config, k, "auto")
    monkeypatch.setattr(hardware, "applied", set())
    hardware.apply(Hardware(32, 8, "RTX 4080", 12))  # plan says turbo on the GPU
    _FakeWhisper.made = []
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=NoCuda))
    monkeypatch.setattr(stt, "pick_device", lambda: ("cuda", "float16"))
    monkeypatch.setattr(stt, "build_hint", lambda: "Onyx")
    t = stt.Transcriber()
    t.load()
    assert t.device == "cpu" and ("small", "cpu", "int8") in _FakeWhisper.made
    assert t.gate.name == "tiny"
