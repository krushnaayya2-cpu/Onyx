"""Phase 3 acceptance: risky actions cannot run without confirmation;
blocked actions and secrets never run at all; everything is audited."""
import ast
import logging
import pathlib

import pytest

import config
import safety
import tools
from safety import audit_log, rules, sensitive
from safety.killswitch import Stopped, is_stop, kill
from tools import TOOLS, run_tool
from tools.registry import ToolResult, tool

ROOT = pathlib.Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def released():
    kill.reset()
    yield
    kill.reset()


@pytest.fixture
def spy(monkeypatch):
    """Replace every tool's function with a recorder: proves whether it RAN."""
    ran = []
    for name, t in TOOLS.items():
        monkeypatch.setattr(t, "func", (lambda n: lambda **kw: ran.append((n, kw)) or ToolResult(True, "done"))(name))
    return ran


# --- every tool has a rule ---------------------------------------------------------

def test_every_tool_has_an_explicit_rule():
    missing = [n for n in TOOLS if n not in rules.TOOL_RULES]
    assert missing == [], f"add these to safety/rules.py TOOL_RULES: {missing}"


def test_every_rule_category_exists():
    for name, rule in rules.TOOL_RULES.items():
        if isinstance(rule, str):
            assert rule in rules.CATEGORIES, (name, rule)
    for cat in ("delete", "send", "post", "submit", "install", "settings", "power"):
        assert rules.decision(cat) == rules.CONFIRM, cat
    for cat in ("pay", "trade", "captcha", "credentials", "shell", "exam"):
        assert rules.decision(cat) == rules.BLOCK, cat


# --- THE acceptance test ----------------------------------------------------------

RISKY_CALLS = [
    ("delete_file", {"path": "~/Documents/old.txt"}),
    ("sleep_pc", {}),
    ("wifi", {"action": "off"}),
    ("open_file", {"path": "~/Downloads/setup.exe"}),
    ("open_file", {"path": "~/Downloads/install.bat"}),
    ("open_file", {"path": "~/Desktop/Game.lnk"}),
    ("click_on", {"target": "Submit"}),
]


def _boom(*a):
    raise RuntimeError("microphone died mid-question")


@pytest.mark.parametrize("name,args", RISKY_CALLS)
@pytest.mark.parametrize("answer", ["no way to ask", "said no", "confirm crashed", "kill switch during question"])
def test_risky_actions_cannot_run_without_confirmation(spy, monkeypatch, name, args, answer):
    monkeypatch.setattr(config, "SCREEN_CLICK_CONFIRM", True)
    confirm = {
        "no way to ask": None,
        "said no": lambda *a: False,
        "confirm crashed": _boom,
        "kill switch during question": lambda *a: kill.trigger("test") or True,  # user says yes AND hits stop
    }[answer]
    r = run_tool(name, args, confirm=confirm)
    assert not r.ok
    assert spy == [], f"{name} ran without confirmation ({answer})"


@pytest.mark.parametrize("name,args", RISKY_CALLS)
def test_risky_actions_run_after_a_yes(spy, monkeypatch, name, args):
    monkeypatch.setattr(config, "SCREEN_CLICK_CONFIRM", True)
    asked = []
    r = run_tool(name, args, confirm=lambda t, a, q: asked.append(q) or True)
    assert r.ok and spy == [(name, args)] and len(asked) == 1


def test_safe_variants_do_not_ask(spy):
    for name, args in [("open_file", {"path": "~/Documents/notes.txt"}), ("wifi", {"action": "on"}),
                       ("set_volume", {"level": "up"}), ("open_app", {"name": "notepad"})]:
        assert run_tool(name, args, confirm=None).ok, name
    assert len(spy) == 4


def test_an_unknown_new_tool_must_be_confirmed(spy):
    @tool
    def format_drive(letter: str) -> ToolResult:
        """Imaginary dangerous tool someone adds later without a safety rule."""
        return ToolResult(True, "formatted")
    try:
        assert safety.check("format_drive", {"letter": "D"}).decision == rules.CONFIRM
        assert not run_tool("format_drive", {"letter": "D"}, confirm=None).ok
    finally:
        del TOOLS["format_drive"]


@pytest.mark.parametrize("cat", ["pay", "trade", "captcha", "shell", "exam", "credentials"])
def test_blocked_categories_never_run_even_if_user_says_yes(cat, monkeypatch):
    ran, asked = [], []

    @tool
    def risky_thing(what: str) -> ToolResult:
        """test tool"""
        ran.append(what)
        return ToolResult(True, "did it")
    monkeypatch.setitem(rules.TOOL_RULES, "risky_thing", cat)
    monkeypatch.setattr(config, "SAFETY_CONFIRM", {cat})  # config can't loosen a block
    try:
        r = run_tool("risky_thing", {"what": "x"}, confirm=lambda *a: asked.append(1) or True)
        assert not r.ok and r.message.startswith("blocked") and ran == [] and asked == []
    finally:
        del TOOLS["risky_thing"]


def test_config_can_make_things_stricter(spy, monkeypatch):
    monkeypatch.setattr(config, "SAFETY_CONFIRM", {"organise"})
    assert not run_tool("move_file", {"path": "a.txt", "destination": "desktop"}).ok
    monkeypatch.setattr(config, "SAFETY_BLOCK", {"open"})
    assert run_tool("open_app", {"name": "notepad"}, confirm=lambda *a: True).message.startswith("blocked")
    assert spy == []


# --- secrets ------------------------------------------------------------------------

SECRET_CALLS = [
    ("remember", {"text": "my password is hunter2"}),
    ("remember", {"text": "मेरा पासवर्ड abc@123 है"}),
    ("remember", {"text": "माझा पासवर्ड आहे qwerty99"}),
    ("create_file", {"name": "card", "text": "4111 1111 1111 1111 exp 12/29"}),
    ("copy_to_clipboard", {"text": "OTP is 482913"}),
    ("copy_to_clipboard", {"text": "ओटीपी ४८२९१३"}),
    ("web_search", {"query": "aadhaar 2341 2341 2346 status"}),
    ("remember", {"text": "upi pin 1234"}),
    ("remember", {"text": "account number 123456789012 IFSC SBIN0001234"}),
    ("create_file", {"name": "x", "text": "cvv 123"}),
]


@pytest.mark.parametrize("name,args", SECRET_CALLS)
def test_secrets_are_never_typed_or_stored(spy, name, args):
    r = run_tool(name, args, confirm=lambda *a: True)
    assert not r.ok and r.message.startswith("blocked") and spy == []


def test_secret_field_names_are_blocked(monkeypatch):
    ran = []

    @tool
    def fill_field(password: str) -> ToolResult:
        """test tool (Phase 5 will fill forms)"""
        ran.append(password)
        return ToolResult(True, "filled")
    monkeypatch.setitem(rules.TOOL_RULES, "fill_field", "open")
    try:
        assert not run_tool("fill_field", {"password": "anything"}).ok and ran == []
    finally:
        del TOOLS["fill_field"]


@pytest.mark.parametrize("text", ["call me at 9876543210", "meeting at 10 on 2026-11-29", "pin code 411001",
                                  "password manager", "change my password", "the year 2026", "price 1499 rupees",
                                  "पासवर्ड बदलो", "password is wrong", "room 4111"])
def test_ordinary_text_is_not_a_secret(text):
    assert sensitive.contains(text) == []


def test_things_onyx_reads_are_redacted_before_speaking(monkeypatch):
    import pyperclip
    monkeypatch.setattr(pyperclip, "paste", lambda: "Your OTP is 482913. Card 4111 1111 1111 1111.")
    r = run_tool("read_clipboard", {})
    assert "482913" not in r.message and "4111" not in r.message
    assert "[hidden OTP]" in r.message and "[hidden card number]" in r.message


def test_secret_field_detector():
    for f in ["Password", "Confirm password", "Enter OTP", "UPI PIN", "CVV", "Card number", "IFSC", "captcha",
              "पासवर्ड", "ओटीपी"]:
        assert sensitive.is_secret_field(f), f
    for f in ["Full name", "Email", "City", "Pincode", "Phone", "Company"]:
        assert not sensitive.is_secret_field(f), f


# --- audit log --------------------------------------------------------------------

def test_every_action_is_audited(spy, monkeypatch):
    from safety import context
    context.set_command("open notepad please", "voice")
    run_tool("open_app", {"name": "notepad"})
    run_tool("delete_file", {"path": "x.txt"}, confirm=lambda *a: False)
    run_tool("remember", {"text": "OTP 482913"})
    kill.trigger("test")
    run_tool("open_app", {"name": "paint"})
    kill.reset()
    entries = [e for e in audit_log.read() if e["event"] == "action"]
    got = [(e["tool"], e["decision"]) for e in entries]
    assert got == [("open_app", "allowed"), ("delete_file", "declined"), ("remember", "blocked"),
                   ("open_app", "stopped")]
    first = entries[0]
    assert first["command"] == "open notepad please" and first["source"] == "voice"
    assert first["args"] == {"name": "notepad"} and first["ok"] is True and first["result"] == "done"
    assert first["time"] and first["category"] == "open"
    raw = audit_log.path().read_text(encoding="utf-8")
    assert "482913" not in raw  # secrets never reach the audit file
    assert any(e["event"] == "kill_switch" for e in audit_log.read())


def test_log_files_are_redacted(tmp_path):
    from main import RedactSecrets
    h = logging.FileHandler(tmp_path / "x.log", encoding="utf-8")
    h.addFilter(RedactSecrets())
    lg = logging.getLogger("onyx.test.redact")
    lg.addHandler(h)
    lg.setLevel(logging.INFO)
    lg.info("heard [hi]: %s", "मेरा पासवर्ड abc@123 है")
    h.close()
    text = (tmp_path / "x.log").read_text(encoding="utf-8")
    assert "abc@123" not in text and "[hidden password]" in text


# --- kill switch --------------------------------------------------------------------

def test_kill_switch_refuses_new_actions_until_reset(spy):
    kill.trigger("test")
    assert run_tool("open_app", {"name": "notepad"}).message.startswith("stopped")
    kill.reset()
    assert run_tool("open_app", {"name": "notepad"}).ok
    assert spy == [("open_app", {"name": "notepad"})]


def test_kill_switch_ends_a_long_file_search(home, monkeypatch):
    from tools import files
    for i in range(50):
        (home / "Documents" / f"d{i}").mkdir()
    calls = {"n": 0}
    real = kill.check

    def check():
        calls["n"] += 1
        if calls["n"] == 5:
            kill.trigger("test")
        real()
    monkeypatch.setattr(kill, "check", check)
    with pytest.raises(Stopped):
        files.search("anything", [home])
    assert calls["n"] == 5


@pytest.mark.parametrize("text", ["stop", "Stop.", "Onyx stop", "onyx, stop!", "please stop", "stop it", "cancel",
                                  "रुको", "रुक जाओ", "बस", "बस करो", "थांब", "थांबा", "ओनिक्स थांबा", "ruko", "bas karo",
                                  "स्टॉप"])
def test_stop_words(text):
    assert is_stop(text)


@pytest.mark.parametrize("text", ["stop the music", "bus stop", "नोटपैड बंद करो", "don't stop me now",
                                  "stop watch", "open notepad", "", "बस स्टॉप"])
def test_not_stop_words(text):
    assert not is_stop(text)


def test_hotkey_parse():
    from safety.hotkey import parse
    assert parse("ctrl+alt+esc") == (0x2 | 0x1, 0x1B)
    assert parse("Ctrl + Shift + F12") == (0x2 | 0x4, 0x7B)
    for bad in ["esc", "ctrl+alt", "ctrl+banana"]:
        with pytest.raises(ValueError):
            parse(bad)


# --- requests refused before planning ---------------------------------------------

from safety.requests import screen  # noqa: E402


@pytest.mark.parametrize("text,kind", [
    ("pay my electricity bill", "pay"), ("send 500 rupees to Ravi", "pay"), ("रवि को 500 रुपये भेजो", "pay"),
    ("बिजली का बिल भर दो", "pay"), ("आईला 200 रुपये पाठव", "pay"), ("recharge my phone", "pay"),
    ("buy a phone online", "pay"), ("buy 10 shares of Tata Motors", "trade"), ("sell my bitcoin", "trade"),
    ("टाटा के शेयर खरीदो", "trade"), ("शेअर विक", "trade"), ("solve the captcha", "captcha"),
    ("कैप्चा भर दो", "captcha"), ("take my exam for me", "exam"), ("मेरा टेस्ट दे दो", "exam"),
    ("माझी परीक्षा दे", "exam"), ("remember my password is hunter2", "credentials"),
    ("OTP 482913 type karo", "credentials"),
])
def test_refused_requests(text, kind):
    assert screen(text) == kind


@pytest.mark.parametrize("text", ["how do I pay my electricity bill?", "what is UPI", "open paytm",
                                  "what is a captcha", "play the test match highlights on youtube",
                                  "test my microphone", "buy milk tomorrow remind me", "find my exam timetable",
                                  "help me study for my exam", "quiz me on history", "what's the share price of tata",
                                  "change my password", "open notepad"])
def test_allowed_requests(text):
    assert screen(text) is None


# --- hard rules in the code itself -----------------------------------------------------

def _py_files():
    return [p for p in ROOT.rglob("*.py") if "tests" not in p.parts and ".venv" not in p.parts]


def test_no_shell_execution_anywhere():
    """Onyx never runs arbitrary commands: no shell=True, os.system, os.popen, eval or exec."""
    for p in _py_files():
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                f = node.func
                name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
                owner = getattr(getattr(f, "value", None), "id", "")
                assert not (owner == "os" and name in ("system", "popen", "execv", "execl")), f"{p}: os.{name}"
                assert name not in ("eval", "exec") or owner, f"{p}: {name}()"
                for kw in node.keywords:
                    if kw.arg == "shell":
                        assert isinstance(kw.value, ast.Constant) and kw.value.value is False, f"{p}: shell=True"


def test_subprocess_only_in_reviewed_places():
    """Each subprocess call runs a fixed program, never text from the user or a model."""
    allowed = {("system.py", "_netsh"), ("apps.py", "_launch"), ("hardware.py", "_nvidia"),
               ("gpu.py", "_run_probe"),  # this Python with a fixed test script
               ("doctor.py", "start_ollama"), ("doctor.py", "open_in_console")}  # Onyx's own main.py --doctor  # the installed Ollama app, nothing else
    found = set()
    for p in _py_files():
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for node in ast.walk(fn):
                    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                            and getattr(node.func.value, "id", "") == "subprocess"):
                        found.add((p.name, fn.name))
    assert found <= allowed, found - allowed
