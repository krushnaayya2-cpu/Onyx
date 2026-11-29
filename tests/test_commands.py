"""Phase 2 acceptance: 27 spoken commands across every tool area.

Each command runs through the real Assistant (wake word stripped -> quick
intent or brain -> tool -> spoken reply). Faked: Windows calls (recorded),
the model's JSON replies (scripted, marked "brain"), audio and the web.
Quick-intent commands need no model at all. For "brain" commands this proves
the plumbing (tool runs, result goes back, answer is spoken); which tool a
real model picks is checked on your PC.
"""
import json
import threading

import pytest
from PIL import Image

import config
import tools.files
from assistant import Assistant, Command
from brain import Brain
from state import State
from tools import system, web
from voice.tts import Speaker
from voice.wake import match_wake


def J(tool=None, args=None, say="", lang="en", more=False):
    return json.dumps({"lang": lang, "say": say, "tool": tool, "args": args or {}, "more": more},
                      ensure_ascii=False)


class Synth:
    def __init__(self):
        self.spoken = []

    def synthesize(self, text, lang):
        self.spoken.append((text, lang))
        raise RuntimeError("no audio in tests")  # text-only path, fast


NETSH = "    SSID                   : HomeNet\n    Signal                 : 80%\n    State : connected"
DDG = ('<a class="result__a" href="https://weather.example/pune">Pune weather</a>'
       '<a class="result__snippet">Sunny, 31 degrees.</a>')


@pytest.fixture
def pc(ollama, launched, win, home, monkeypatch, tmp_path):
    """A fake Windows PC with some windows, files, a volume knob, Wi-Fi..."""
    import pyperclip

    from tests.test_tools_system import FakeVolume
    win.add(1, "Untitled - Notepad", "notepad.exe")
    win.add(2, "Inbox - Google Chrome", "chrome.exe")
    (home / "Documents" / "Resume 2026.pdf").write_bytes(b"%PDF")
    (home / "Documents" / "notes.txt").write_text("Buy milk. Call Ravi at 6.", encoding="utf-8")
    (home / "Downloads" / "resume_old.docx").write_bytes(b"PK\0")
    vol = FakeVolume(50)
    monkeypatch.setattr(system, "volume", vol)

    class Bright:
        level = 50
        def get(self): return self.level
        def set(self, p): self.level = p
    bright = Bright()
    monkeypatch.setattr(system, "brightness", bright)
    monkeypatch.setattr(system, "grabber", lambda: Image.new("RGB", (1920, 1080), "white"))
    monkeypatch.setattr(system, "_netsh", lambda *a: NETSH)
    clip = {"v": ""}
    monkeypatch.setattr(pyperclip, "copy", lambda t: clip.update(v=t))
    monkeypatch.setattr(pyperclip, "paste", lambda: clip["v"])
    binned = []
    monkeypatch.setattr(tools.files, "recycler", binned.append)

    class _Resp:
        def __init__(self, text, ctype="text/html"):
            self.text, self.headers = text, {"Content-Type": ctype}
        def raise_for_status(self): pass
    fake_requests = type("R", (), dict(
        post=staticmethod(lambda *a, **k: _Resp(DDG)),
        get=staticmethod(lambda *a, **k: _Resp("<title>Monsoon</title><p>The monsoon reaches Pune in June.</p>"))))
    monkeypatch.setattr(web, "requests", fake_requests)  # only the web tools, not the brain
    monkeypatch.setattr(config, "OLLAMA_URL", ollama.url)
    monkeypatch.setattr(config, "VISION_MODEL", config.OLLAMA_MODEL)
    monkeypatch.setattr(config, "SCREEN_CLICK_CONFIRM", True)

    st = State()
    synth = Synth()
    speaker = Speaker(st, synth=synth, printer=lambda *_: None)
    a = Assistant(st, speaker, Brain(url=ollama.url), printer=lambda *_: None)
    calls = []
    import assistant as assistant_mod
    real = assistant_mod.run_tool
    monkeypatch.setattr(assistant_mod, "run_tool",
                        lambda name, args, confirm=None: calls.append((name, args)) or real(name, args, confirm))

    class PC:
        pass
    pc = PC()
    pc.__dict__.update(a=a, st=st, synth=synth, speaker=speaker, calls=calls, win=win, launched=launched,
                       home=home, vol=vol, bright=bright, clip=clip, binned=binned, ollama=ollama)

    def say(heard, lang, replies=(), answer=None):
        """The user says `heard` (as Whisper would write it); returns what Onyx said."""
        ollama.replies = list(replies)
        start = len(synth.spoken)
        if answer is not None:
            def respond():
                a.expecting_answer.wait(5)
                a.submit(answer)
            threading.Thread(target=respond, daemon=True).start()
        wm = match_wake(heard)
        assert wm.matched, heard
        a.handle(Command(wm.command, lang, "voice"))
        speaker.wait(5)
        return [s for s, _ in synth.spoken[start:]], [l for _, l in synth.spoken[start:]]
    pc.say = say
    return pc


# --- apps -------------------------------------------------------------------------

def test_01_open_notepad(pc):
    said, langs = pc.say("Onyx, open Notepad.", "en")
    assert pc.launched == ["notepad.exe"] and said == ["Opening Notepad."]


def test_02_close_chrome_hindi(pc):
    said, langs = pc.say("ओनिक्स, क्रोम बंद करो", "hi")
    assert pc.calls == [("close_app", {"name": "chrome"})] and ("close", 2) in pc.win.calls
    assert langs == ["hi"]


def test_03_switch_to_chrome_marathi(pc):
    said, langs = pc.say("ओनिक्स, क्रोमवर जा", "hi")
    assert ("focus", 2) in pc.win.calls and langs == ["mr"]


def test_04_which_apps_are_open_brain(pc):
    said, _ = pc.say("Onyx, which apps are open?", "en", [
        J("list_open_apps"), J(say="Notepad and Chrome are open.")])
    assert pc.calls == [("list_open_apps", {})]
    assert "Untitled - Notepad" in pc.ollama.requests[-1]["messages"][-1]["content"]  # result went back
    assert said == ["Notepad and Chrome are open."]


# --- files ------------------------------------------------------------------------

def test_05_find_resume_brain(pc):
    said, _ = pc.say("Onyx, find my resume", "en", [
        J("find_files", {"name": "resume"}), J(say="I found two resumes.")])
    assert "Resume 2026.pdf" in pc.ollama.requests[-1]["messages"][-1]["content"]
    assert said == ["I found two resumes."]


def test_06_open_resume_two_steps_brain(pc):
    said, _ = pc.say("Onyx, open my resume", "en", [
        J("find_files", {"name": "resume"}, more=True),
        J("open_file", {"path": "~/Documents/Resume 2026.pdf"}, say="Opening your resume.")])
    assert [c[0] for c in pc.calls] == ["find_files", "open_file"]
    assert pc.launched == [str(pc.home / "Documents" / "Resume 2026.pdf")]
    assert said == ["Opening your resume."]


def test_07_create_file_brain(pc):
    pc.say("Onyx, make a file called shopping with eggs and milk", "en", [
        J("create_file", {"name": "shopping", "text": "eggs\nmilk"}, say="Created it.")])
    assert (pc.home / "Documents" / "shopping.txt").read_text() == "eggs\nmilk"


def test_08_read_notes_hindi_brain(pc):
    said, langs = pc.say("ओनिक्स, मेरी notes फाइल पढ़ो", "hi", [
        J("read_file", {"path": "notes.txt"}, lang="hi"),
        J(say="इसमें लिखा है: दूध खरीदना और छह बजे रवि को फोन करना।", lang="hi")])
    assert "Call Ravi at 6" in pc.ollama.requests[-1]["messages"][-1]["content"]
    assert langs == ["hi"]


def test_09_move_file_brain(pc):
    pc.say("Onyx, move notes.txt to the desktop", "en", [
        J("move_file", {"path": "notes.txt", "destination": "desktop"}, say="Moved.")])
    assert (pc.home / "Desktop" / "notes.txt").exists()


def test_10_delete_asks_first_marathi_brain(pc):
    said, langs = pc.say("ओनिक्स, जुना resume डिलीट कर", "mr", [
        J("delete_file", {"path": "downloads/resume_old.docx"}, lang="mr"),
        J(say="झालं, रीसायकल बिनमध्ये टाकलं.", lang="mr")], answer="होय")
    assert pc.binned == [pc.home / "Downloads" / "resume_old.docx"]
    assert "रीसायकल बिनमध्ये टाकू का" in said[0]  # asked in Marathi before deleting


def test_10b_delete_refused(pc):
    said, _ = pc.say("Onyx, delete my old resume", "en", [
        J("delete_file", {"path": "downloads/resume_old.docx"})], answer="no")
    assert pc.binned == [] and said[-1] == "Okay, I won't."


# --- system -----------------------------------------------------------------------

def test_11_volume_40(pc):
    said, _ = pc.say("Onyx, set the volume to 40 percent", "en")
    assert pc.vol.level == 40 and said == ["Volume 40%."]


def test_12_volume_down_marathi(pc):
    said, langs = pc.say("ओनिक्स आवाज कमी कर", "hi")
    assert pc.vol.level == 40 and langs == ["mr"]


def test_13_brightness_up(pc):
    pc.say("Onyx, brightness up", "en")
    assert pc.bright.level == 70


def test_14_screenshot_hindi(pc):
    said, _ = pc.say("ओनिक्स स्क्रीनशॉट लो", "hi")
    assert list((pc.home / "Pictures" / "Screenshots").glob("Onyx_*.png"))
    assert said == ["स्क्रीनशॉट सेव हो गया।"]


def test_15_lock(pc):
    pc.say("Onyx, lock the screen", "en")
    assert ("lock",) in pc.win.calls


def test_16_battery_hindi(pc, monkeypatch):
    import psutil
    monkeypatch.setattr(psutil, "sensors_battery", lambda: type("B", (), dict(
        percent=76, power_plugged=True, secsleft=psutil.POWER_TIME_UNLIMITED))())
    said, _ = pc.say("ओनिक्स बैटरी कितनी है", "hi")
    assert said == ["बैटरी 76 प्रतिशत है, चार्ज हो रही है।"]


def test_17_time_marathi(pc):
    said, langs = pc.say("ओनिक्स किती वाजले", "mr")
    assert said[0].startswith("आता ") and "वाजले आहेत" in said[0] and langs == ["mr"]


def test_18_clipboard_brain(pc):
    pc.say("Onyx, copy hello world to the clipboard", "en", [
        J("copy_to_clipboard", {"text": "hello world"}, say="Copied.")])
    assert pc.clip["v"] == "hello world"


def test_19_wifi_status_hinglish_brain(pc):
    said, _ = pc.say("Onyx wifi connected hai kya", "hi", [
        J("wifi_status", lang="hi"), J(say="हाँ, आप HomeNet से जुड़े हैं।", lang="hi")])
    assert "HomeNet" in pc.ollama.requests[-1]["messages"][-1]["content"]
    assert said == ["हाँ, आप HomeNet से जुड़े हैं।"]


# --- windows -----------------------------------------------------------------------

def test_20_snap_chrome_left(pc):
    pc.say("Onyx, snap chrome to the left", "en")
    assert ("move", 2, 0, 0, 960, 1040) in pc.win.calls


def test_21_minimize_window_hindi(pc):
    pc.say("ओनिक्स विंडो छोटी करो", "hi")
    assert ("show", 1, 6) in pc.win.calls  # the front window (Notepad)


# --- media -------------------------------------------------------------------------

def test_22_next_song_marathi(pc):
    said, langs = pc.say("ओनिक्स पुढचं गाणं", "mr")
    assert ("press", "next") in pc.win.calls and langs == ["mr"]


def test_23_youtube_hinglish(pc):
    pc.say("Onyx youtube pe arijit singh chalao", "hi")
    assert pc.launched == ["https://www.youtube.com/results?search_query=arijit+singh"]


def test_24_pause_music(pc):
    said, _ = pc.say("Onyx, pause the music", "en")
    assert ("press", "play_pause") in pc.win.calls and said == []  # silence is the answer


# --- screen ------------------------------------------------------------------------

def test_25_whats_on_screen_brain(pc):
    said, _ = pc.say("Onyx, what's on my screen?", "en", [
        J("describe_screen"), "Notepad with a shopping list, and Chrome behind it.",
        J(say="You have Notepad open with a shopping list.")])
    assert said == ["You have Notepad open with a shopping list."]
    assert (config.LOG_DIR / "computer_use.jsonl").exists()


def test_26_click_by_sight_asks_brain(pc):
    pc.say("Onyx, click the Save button", "en", [
        J("click_on", {"target": "Save button"}), json.dumps({"found": True, "x": 100, "y": 50}),
        J(say="Clicked Save.")], answer="yes")
    assert ("click", 150, 75) in pc.win.calls  # 1920px screen seen at 1280px


# --- web ---------------------------------------------------------------------------

def test_27_web_search_brain(pc):
    said, _ = pc.say("Onyx, search the web for Pune weather", "en", [
        J("web_search", {"query": "Pune weather"}), J(say="It's sunny in Pune, 31 degrees.")])
    assert "Sunny, 31 degrees" in pc.ollama.requests[-1]["messages"][-1]["content"]
    assert said == ["It's sunny in Pune, 31 degrees."]


def test_28_summarise_page_brain(pc):
    said, _ = pc.say("Onyx, read weather.example/monsoon and summarise it", "en", [
        J("read_webpage", {"url": "weather.example/monsoon"}), J(say="The monsoon reaches Pune in June.")])
    assert "reaches Pune in June" in pc.ollama.requests[-1]["messages"][-1]["content"]


def test_tool_failure_is_explained_by_the_brain(pc):
    said, _ = pc.say("Onyx, open the file tax return 1999", "en", [
        J("open_file", {"path": "tax return 1999"}), J(say="I couldn't find that file.")])
    assert "failed: can't find" in pc.ollama.requests[-1]["messages"][-1]["content"]
    assert said == ["I couldn't find that file."]


def test_steps_are_capped(pc):
    loop = J("get_time", more=True)
    pc.say("Onyx, keep checking the time", "en", [loop] * 10)
    assert len(pc.calls) == config.MAX_TOOL_STEPS
