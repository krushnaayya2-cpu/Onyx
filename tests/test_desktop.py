"""Phase 9: settings (saved, applied, changed by voice), tray menu, start with
Windows, spoken error messages."""
import json
import sys
import threading

import pytest

import config
import settings
from desktop import autostart
from desktop.settings_window import save_form
from desktop.tray import TrayActions, icon_image
from state import State


# --- settings file ---------------------------------------------------------------------

def test_defaults_save_and_survive_restart():
    assert settings.get("reply_language") == "auto" and settings.get("voice") == "female"
    settings.set("voice", "male")
    settings.set("speech_rate", 20)
    saved = json.loads((config.DATA_DIR / "settings.json").read_text(encoding="utf-8"))
    assert saved["voice"] == "male" and saved["speech_rate"] == 20
    settings._values.clear()  # a restart
    settings.load()
    assert settings.get("voice") == "male" and settings.get("speech_rate") == 20


def test_settings_apply_to_the_running_assistant():
    settings.set("voice", "male")
    assert config.VOICES["hi"] == "hi-IN-MadhurNeural" and config.VOICES["mr"] == "mr-IN-ManoharNeural"
    settings.set("speech_rate", -15)
    assert config.TTS_RATE == "-15%"
    settings.set("ai_monthly_budget_usd", 12)
    assert config.AI_MONTHLY_BUDGET_USD == 12.0
    settings.set("barge_in", "off")
    assert config.BARGE_IN is False
    settings.set("reply_language", "mr")
    assert config.DEFAULT_LANG == "mr" and settings.reply_language() == "mr"


@pytest.mark.parametrize("key,value", [("voice", "robot"), ("reply_language", "fr"), ("colour", "blue")])
def test_bad_values_are_refused(key, value):
    with pytest.raises((KeyError, ValueError)):
        settings.set(key, value)


def test_values_are_kept_in_range_and_bad_file_entries_ignored():
    assert settings.set("speech_rate", 400) == 50 and settings.set("wake_strictness", 0.1) == 0.6
    (config.DATA_DIR / "settings.json").write_text('{"voice": "robot", "speech_rate": 10}', encoding="utf-8")
    settings._values.clear()
    settings.load()
    assert settings.get("voice") == "female" and settings.get("speech_rate") == 10


def test_settings_window_form_logic(monkeypatch):
    state = {"on": False}
    monkeypatch.setattr(autostart, "is_enabled", lambda: state["on"])
    monkeypatch.setattr(autostart, "enable", lambda: state.update(on=True))
    monkeypatch.setattr(autostart, "disable", lambda: state.update(on=False))
    changed = save_form({"reply_language": "hi", "voice": "female", "speech_rate": 5, "autostart": True})
    assert changed == ["reply_language", "autostart"] and state["on"]
    assert save_form({"reply_language": "hi", "autostart": True}) == []


# --- by voice -----------------------------------------------------------------------------

@pytest.fixture
def onyx(ollama, launched):
    from assistant import Assistant, Command
    from brain import Brain
    from tests.test_commands import Synth
    from voice.tts import Speaker
    st = State()
    synth = Synth()
    a = Assistant(st, Speaker(st, synth=synth, printer=lambda *_: None), Brain(url=ollama.url),
                  printer=lambda *_: None)

    def say(text, lang="en", answer=None):
        if answer is not None:
            def respond():
                a.expecting_answer.wait(10)
                a.submit(answer)
            threading.Thread(target=respond, daemon=True).start()
        start = len(synth.spoken)
        a.handle(Command(text, lang, "voice"))
        a.speaker.wait(10)
        return synth.spoken[start:]
    return type("O", (), dict(say=staticmethod(say), a=a, ollama=ollama, launched=launched))


def test_change_your_voice_to_hindi(onyx):
    said = onyx.say("change your voice to Hindi")
    assert said == [("ठीक है, अब से मैं हिंदी में बोलूँगी।", "hi")]  # confirmed in Hindi, Hindi voice
    assert settings.get("reply_language") == "hi"
    said = onyx.say("open notepad")  # asked in English...
    assert said == [("नोटपैड खोल रही हूँ।", "hi")]  # ...answered in Hindi, with the Hindi app name
    onyx.ollama.reply = '{"lang": "hi", "say": "ठीक हूँ।", "tool": null, "args": {}}'
    onyx.say("how are you today my friend")
    assert "(the user asked you to always reply in hi)" in onyx.ollama.requests[-1]["messages"][-1]["content"]
    said = onyx.say("reply in my language")
    assert settings.get("reply_language") == "auto"
    assert onyx.say("open notepad") == [("Opening Notepad.", "en")]


@pytest.mark.parametrize("said,key,value,lang", [
    ("मराठीत बोल", "reply_language", "mr", "mr"),
    ("हिंदी में बोलो", "reply_language", "hi", "hi"),
    ("always speak in English", "reply_language", "en", "en"),
    ("use a male voice", "voice", "male", "en"),
    ("पुरुष की आवाज़ में बोलो", "voice", "male", "hi"),
    ("speak slower", "speech_rate", -5, "en"),
    ("थोड़ा जल्दी बोलो", "speech_rate", 15, "hi"),
    ("हळू बोल", "speech_rate", -5, "mr"),
])
def test_voice_commands_change_settings(onyx, said, key, value, lang):
    out = onyx.say(said, "hi" if lang != "en" else "en")
    assert settings.get(key) == value
    assert out and out[-1][1] == lang
    assert onyx.ollama.requests == []  # instant, no model


def test_start_with_windows_asks_first(onyx, monkeypatch):
    calls = []
    monkeypatch.setattr(autostart, "enable", lambda: calls.append("on"))
    monkeypatch.setattr(autostart, "disable", lambda: calls.append("off"))
    said = onyx.say("start automatically with windows", answer="no")
    assert calls == [] and said[-1][0] == "Okay, I won't."
    said = onyx.say("start automatically with windows", answer="yes")
    assert calls == ["on"] and said[-1][0] == "Done, I'll start with Windows."


def test_open_settings_by_voice(onyx, monkeypatch):
    import tools.preferences
    opened = []
    monkeypatch.setattr(tools.preferences, "ui_hook", lambda: opened.append(1))
    said = onyx.say("open your settings")
    assert opened == [1] and said == [("Here are my settings.", "en")]


# --- tray ----------------------------------------------------------------------------------

def test_tray_menu(monkeypatch):
    st = State()
    hits = []
    monkeypatch.setattr(autostart, "is_enabled", lambda: False)
    t = TrayActions(st, on_stop=lambda: hits.append("stop"), on_settings=lambda: hits.append("settings"),
                    on_quit=lambda: hits.append("quit"))
    labels = [label for label, _, _ in t.items()]
    assert labels == ["Pause listening", "Stop everything (Ctrl+Alt+Esc)", "Settings…", "Fix Onyx…", "Open logs",
                      "Start with Windows", "Quit Onyx"]
    t.toggle_pause()
    assert st.paused and t.items()[0][2]() is True
    t.stop(), t.settings(), t.quit()
    assert hits == ["stop", "settings", "quit"]
    img = icon_image(paused=True)
    assert img.size == (64, 64) and img.mode == "RGBA"


# --- spoken errors ---------------------------------------------------------------------------

def test_microphone_loss_and_return_are_spoken(onyx):
    from voice.mic import MicError
    tries = {"n": 0}

    class Mic:
        def stop(self):
            pass

        def start(self):
            tries["n"] += 1
            if tries["n"] == 1:
                raise MicError("device unplugged")
    onyx.a.mic = Mic()
    onyx.a._recover_mic()
    onyx.a._recover_mic()
    onyx.a.speaker.wait(5)
    spoken = [s for s, _ in onyx.a.speaker.synth.spoken]
    assert spoken == ["The microphone was disconnected. I'll keep trying.", "The microphone is back."]


def test_autostart_command_uses_pythonw_and_main():
    cmd = autostart.command()
    assert cmd.endswith('main.py" --background') and str(config.BASE_DIR) in cmd
