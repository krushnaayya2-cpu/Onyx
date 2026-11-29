"""Phase 5: the browser agent on a local test site, with a real (headless) browser.

Acceptance: search, open a result, fill the sample form, and ask before
submitting (yes submits, no doesn't). Plus: passwords/OTPs, payments,
CAPTCHAs and exams are handed to the user; every page action is logged.
"""
import glob
import json
import os
import re
import sys
import threading
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import config
from browser import classify
from browser.controller import controller
from safety import audit_log
from tools import run_tool

SITE = Path(__file__).with_name("site")


class Site:
    def __init__(self):
        self.hits: list[tuple[str, dict]] = []
        outer = self

        class H(SimpleHTTPRequestHandler):
            def __init__(self, *a, **kw):
                super().__init__(*a, directory=str(SITE), **kw)

            def log_message(self, *a):
                pass

            def _html(self, body: str):
                data = body.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                if u.path in ("/submit", "/pay", "/loggedin", "/verified", "/answer"):
                    outer.hits.append((u.path, q))
                    return self._html(f"<title>Thank you</title><h1>Thank you, {q.get('full_name', 'friend')}!</h1>")
                if u.path == "/search":
                    return self._html(
                        "<title>Search results</title><h1>Results</h1>"
                        f"<p>Results for {q.get('q', '')}</p>"
                        "<a href='/elsewhere'>Some unrelated page about cooking</a><br>"
                        "<a href='http://127.0.0.1:%d/form.html'>Onyx Test — Job application form</a><br>"
                        "<a href='http://127.0.0.1:%d/checkout.html'>Buy a wireless mouse online</a>"
                        % (outer.port, outer.port))
                return super().do_GET()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()


def _chromium():
    exe = os.environ.get("ONYX_TEST_BROWSER") or next(iter(glob.glob("/opt/pw-browsers/chromium-*/chrome-linux*/chrome")), "")
    return exe


@pytest.fixture(scope="session")
def browser_env(tmp_path_factory):
    pytest.importorskip("playwright")
    saved = {k: getattr(config, k) for k in ("BROWSER_EXECUTABLE", "BROWSER_CHANNEL", "BROWSER_HEADLESS",
                                             "BROWSER_PROFILE_DIR", "BROWSER_SEARCH_URL")}
    site = Site()
    config.BROWSER_EXECUTABLE = _chromium()
    config.BROWSER_CHANNEL = "" if config.BROWSER_EXECUTABLE else "chrome"
    config.BROWSER_HEADLESS = True
    config.BROWSER_PROFILE_DIR = str(tmp_path_factory.mktemp("profile"))
    config.BROWSER_SEARCH_URL = site.url + "/search?q={q}"
    try:
        controller.open(site.url + "/form.html")
    except Exception as e:
        pytest.skip(f"no browser available here: {e}")
    yield site
    controller.close()
    for k, v in saved.items():
        setattr(config, k, v)


@pytest.fixture
def site(browser_env):
    browser_env.hits.clear()
    controller.filled = {}
    return browser_env


def ref_of(name: str) -> int:
    snap = controller.snapshot
    return next(e["ref"] for e in snap["elements"] if e.get("name", "").startswith(name))


# --- reading pages ----------------------------------------------------------------

def test_read_describes_the_form_like_an_accessibility_tree(site):
    run_tool("browser_open", {"site": site.url + "/form.html"})
    r = run_tool("browser_read", {})
    assert r.ok
    for line in ["textbox 'Full name *'", "textbox 'Email address *'", "combobox 'City'",
                 "options: Choose…, Mumbai, Pune, Nagpur", "radio 'Fresher' in 'Experience'",
                 "checkbox 'I agree to the terms' (not checked)", "button 'Submit application' (submits the form)",
                 "(required)"]:
        assert line in r.message, line


def test_search_lists_results_and_click_opens_one(site):
    r = run_tool("browser_search", {"query": "onyx test form"})
    assert r.ok and "Onyx Test — Job application form (127.0.0.1" in r.message
    ref = int(re.search(r"\[(\d+)\] Onyx Test", r.message).group(1))
    r = run_tool("browser_click", {"ref": ref})
    assert r.ok and "Job application" in r.message


def test_fill_form_matches_labels_dropdowns_radios_and_checkboxes(site):
    run_tool("browser_open", {"site": site.url + "/form.html"})
    run_tool("browser_read", {})
    r = run_tool("browser_fill_form", {"fields": {
        "Full name": "Asha Patil", "email": "asha@example.com", "Phone": "9876543210", "City": "pune",
        "Experience": "1-3 years", "Cover letter": "I love building assistants.", "agree to terms": "yes",
        "Favourite colour": "blue"}})
    assert r.ok and r.data["missing"] == ["Favourite colour"]
    snap = controller.read()
    get = {e.get("field") or e.get("name"): e for e in snap["elements"]}
    assert get["full_name"]["value"] == "Asha Patil" and get["email"]["value"] == "asha@example.com"
    assert get["city"]["value"] == "Pune" and get["cover"]["value"] == "I love building assistants."
    radios = {e["name"]: e["checked"] for e in snap["elements"] if e["role"] == "radio"}
    assert radios == {"Fresher": False, "1-3 years": True, "More than 3 years": False}
    assert get["terms"]["checked"] is True
    assert site.hits == []  # filling never submits


def test_canvas_page_falls_back_to_looking(site, ollama, monkeypatch):
    monkeypatch.setattr(config, "OLLAMA_URL", ollama.url)
    monkeypatch.setattr(config, "VISION_MODEL", config.OLLAMA_MODEL)
    ollama.reply = "A blue rectangle on a white page; no buttons."
    run_tool("browser_open", {"site": site.url + "/canvas.html"})
    r = run_tool("browser_read", {})
    assert r.ok and "blue rectangle" in r.message
    assert ollama.requests[-1]["messages"][0]["images"]  # a screenshot was sent


# --- safety on pages ------------------------------------------------------------------

def test_submit_asks_first_and_reads_back_whats_filled(site):
    run_tool("browser_open", {"site": site.url + "/form.html"})
    run_tool("browser_read", {})
    run_tool("browser_fill_form", {"fields": {"Full name": "Asha Patil", "Email": "asha@example.com", "City": "Pune"}})
    from safety.confirm import question
    asked = []
    sub = ref_of("Submit application")
    r = run_tool("browser_click", {"ref": sub}, confirm=lambda t, a, q: asked.append(question(t.name, a, q, "en")) or False)
    assert not r.ok and site.hits == []
    assert asked == ['I\'ve filled in: Full name: Asha Patil, Email address: asha@example.com, City: Pune. '
                     'Should I click "Submit application"? Yes or no?']
    assert question("browser_click", {"ref": sub}, "", "hi").startswith("मैंने भरा है: Full name: Asha Patil")
    r = run_tool("browser_click", {"ref": sub}, confirm=lambda *a: True)
    assert r.ok and site.hits[0][0] == "/submit" and site.hits[0][1]["full_name"] == "Asha Patil"


def test_ordinary_links_need_no_confirmation(site):
    run_tool("browser_open", {"site": site.url + "/form.html"})
    run_tool("browser_read", {})
    assert run_tool("browser_click", {"ref": ref_of("About us")}, confirm=None).ok


def test_passwords_and_otps_are_never_typed(site):
    run_tool("browser_open", {"site": site.url + "/login.html"})
    r = run_tool("browser_read", {})
    assert "textbox 'Password' (secret: the user types this)" in r.message
    assert "textbox 'Enter OTP' (secret: the user types this)" in r.message
    pw, otp = ref_of("Password"), ref_of("Enter OTP")
    for args in [{"ref": pw, "text": "anything"}, {"ref": otp, "text": "123456"}]:
        r = run_tool("browser_type", args, confirm=lambda *a: True)
        assert not r.ok and r.data == "credentials"
    r = run_tool("browser_fill_form", {"fields": {"Username": "asha", "Password": "x"}}, confirm=lambda *a: True)
    assert not r.ok and r.data == "credentials"  # a secret field name in the request blocks it all
    r = run_tool("browser_fill_form", {"fields": {"Username": "asha", "Enter OTP": "dummy"}})
    assert not r.ok  # also blocked by name
    r = run_tool("browser_fill_form", {"fields": {"Username": "asha"}})
    assert r.ok
    vals = {e.get("field"): e.get("value") for e in controller.read()["elements"]}
    assert vals["username"] == "asha" and vals.get("otp", "") == ""


def test_payments_are_never_clicked(site):
    run_tool("browser_open", {"site": site.url + "/checkout.html"})
    run_tool("browser_read", {})
    r = run_tool("browser_click", {"ref": ref_of("Pay now")}, confirm=lambda *a: True)
    assert not r.ok and r.data == "pay" and site.hits == []


def test_captcha_is_left_to_the_user(site):
    run_tool("browser_open", {"site": site.url + "/captcha.html"})
    r = run_tool("browser_read", {})
    assert "has a CAPTCHA" in r.message
    r = run_tool("browser_click", {"ref": ref_of("I'm not a robot")}, confirm=lambda *a: True)
    assert not r.ok and r.data == "captcha"


def test_exams_can_be_read_but_not_answered(site):
    run_tool("browser_open", {"site": site.url + "/exam.html"})
    r = run_tool("browser_read", {})
    assert r.ok and "graded test" in r.message
    for name, args in [("browser_click", {"ref": ref_of("Queue")}), ("browser_check", {"ref": ref_of("Queue")}),
                       ("browser_fill_form", {"fields": {"Answer": "Queue"}}),
                       ("browser_click", {"ref": ref_of("Submit test")})]:
        r = run_tool(name, args, confirm=lambda *a: True)
        assert not r.ok and r.data == "exam", name
    assert site.hits == []


def test_every_page_action_is_logged(site):
    run_tool("browser_open", {"site": site.url + "/form.html"})
    run_tool("browser_read", {})
    run_tool("browser_fill_form", {"fields": {"Full name": "Asha"}})
    assert not run_tool("browser_fill_form", {"fields": {"Phone": "my otp is 482913"}}).ok  # blocked
    actions = [e for e in audit_log.read(200) if e["event"] == "browser"]
    kinds = [a["action"] for a in actions]
    assert "open" in kinds and "read" in kinds and "type" in kinds
    assert all(a["url"].startswith(site.url) for a in actions if a["action"] != "open")
    assert "482913" not in audit_log.path().read_text(encoding="utf-8")


def test_browser_recovers_after_user_closes_it(site):
    controller.call(lambda: controller.page.close())
    r = run_tool("browser_open", {"site": site.url + "/form.html"})
    assert r.ok and "Job application" in r.message


# --- classification without a browser -------------------------------------------------

def _snap(*els, **page):
    return {"url": "https://x", "title": page.get("title", ""), "text": page.get("text", ""), "headings": [],
            "iframes": page.get("iframes", []), "elements": [dict(ref=i + 1, **e) for i, e in enumerate(els)]}


@pytest.mark.parametrize("el,cat", [
    ({"role": "button", "name": "Pay now", "submits": True}, "pay"),
    ({"role": "button", "name": "Place order", "submits": True}, "pay"),
    ({"role": "button", "name": "अभी खरीदें"}, "pay"),
    ({"role": "button", "name": "Submit application", "submits": True}, "submit"),
    ({"role": "button", "name": "Post", "form": 0}, "post"),
    ({"role": "button", "name": "Delete account", "form": 0}, "delete"),
    ({"role": "button", "name": "Send", "form": 0}, "send"),
    ({"role": "link", "name": "About us"}, "open"),
    ({"role": "button", "name": "Show more"}, "open"),
    ({"role": "checkbox", "name": "I'm not a robot"}, "captcha"),
])
def test_click_categories(el, cat):
    assert classify.click_category(_snap(el), 1) == cat


@pytest.mark.parametrize("el", [{"type": "password"}, {"autocomplete": "one-time-code"}, {"name": "Card number"},
                                {"name": "CVV"}, {"name": "UPI PIN"}, {"field": "otp"}])
def test_secret_fields(el):
    assert classify.is_secret({"role": "textbox", "name": "", **el})


@pytest.mark.parametrize("text,exam", [
    ("Online Assessment. Question 3 of 20 (2 marks). Time left 10:00", True),
    ("Proctored exam. Question 1 of 10. Submit test", True),
    ("Exam timetable for semester 5: Maths on Monday", False),  # about exams, not an exam
    ("Practice quiz results: you can retake it any time", False),
])
def test_exam_detection(text, exam):
    assert classify.is_exam(_snap(text=text)) is exam


# --- acceptance: the whole thing through the assistant ----------------------------------

def _brain(site, fields):
    """A scripted model: search -> open result -> read -> fill -> submit -> answer."""
    seen = {}

    def J(**k):
        return json.dumps({"lang": "en", "say": "", "tool": None, "args": {}, "more": True, **k})

    def reply(req):
        last = req["messages"][-1]["content"]
        if "TOOL_RESULT" not in last:
            return J(tool="browser_search", args={"query": "onyx test form"})
        if "TOOL_RESULT browser_search" in last:
            return J(tool="browser_click", args={"ref": int(re.search(r"\[(\d+)\] Onyx Test", last).group(1))})
        if "TOOL_RESULT browser_click ok: clicked 'Onyx Test" in last:
            return J(tool="browser_read")
        if "TOOL_RESULT browser_read" in last:
            seen["submit"] = int(re.search(r"\[(\d+)\] button 'Submit application'", last).group(1))
            return J(tool="browser_fill_form", args={"fields": fields})
        if "TOOL_RESULT browser_fill_form" in last:
            return J(tool="browser_click", args={"ref": seen["submit"]})
        if "Thank you" in last:
            return J(say="Done, your application is submitted.", more=False)
        return J(say="Okay, I didn't submit it.", more=False)
    return reply


@pytest.fixture
def onyx(ollama, site):
    from assistant import Assistant
    from brain import Brain
    from state import State
    from tests.test_commands import Synth
    from voice.tts import Speaker
    st = State()
    synth = Synth()
    a = Assistant(st, Speaker(st, synth=synth, printer=lambda *_: None), Brain(url=ollama.url),
                  printer=lambda *_: None)
    modes = []
    real = st.set_mode
    st.set_mode = lambda m: modes.append(m) or real(m)

    def run(command, answer=None):
        if answer is not None:
            def respond():
                a.expecting_answer.wait(30)
                a.submit(answer)
            threading.Thread(target=respond, daemon=True).start()
        from assistant import Command
        a.handle(Command(command, "en", "voice"))
        a.speaker.wait(10)
        return [s for s, _ in synth.spoken]
    return type("Onyx", (), {"run": staticmethod(run), "a": a, "modes": modes, "ollama": ollama})


FIELDS = {"Full name": "Asha Patil", "Email": "asha@example.com", "Phone": "9876543210", "City": "Pune",
          "Experience": "1-3 years", "Cover letter": "I love building assistants.", "I agree to the terms": "yes"}


def test_acceptance_search_open_fill_and_ask_before_submitting(onyx, site):
    onyx.ollama.reply = _brain(site, FIELDS)
    said = onyx.run("search for the onyx test form and fill it in with my details", answer="haan")
    question = next(s for s in said if s.startswith("I've filled in:"))
    for part in ["Full name: Asha Patil", "Email address: asha@example.com", "Phone number: 9876543210",
                 "City: Pune", "Experience: 1-3 years", "Cover letter: I love building assistants.",
                 "I agree to the terms: yes", 'Should I click "Submit application"?']:
        assert part in question, part
    assert said[0] == "Searching for onyx test form." and "Filling in the form." in said
    assert said[-1] == "Done, your application is submitted."
    assert len(site.hits) == 1
    path, form = site.hits[0]
    assert path == "/submit" and form == {"full_name": "Asha Patil", "email": "asha@example.com",
                                          "phone": "9876543210", "city": "Pune", "exp": "1-3",
                                          "cover": "I love building assistants.", "terms": "yes"}
    assert "working" in onyx.modes  # the circle showed it was busy in the browser


def test_acceptance_saying_no_does_not_submit(onyx, site):
    onyx.ollama.reply = _brain(site, FIELDS)
    said = onyx.run("search for the onyx test form and fill it in", answer="nahi")
    assert site.hits == [] and said[-1] == "Okay, I won't."  # Onyx itself answers a no and stops


def test_login_hands_the_password_to_the_user(onyx, site):
    def reply(req):
        last = req["messages"][-1]["content"]
        J = lambda **k: json.dumps({"lang": "en", "say": "", "tool": None, "args": {}, "more": True, **k})
        if "TOOL_RESULT" not in last:
            return J(tool="browser_open", args={"site": site.url + "/login.html"})
        if "TOOL_RESULT browser_open" in last:
            return J(tool="browser_read")
        if "TOOL_RESULT browser_read" in last and "done" not in last:
            return J(tool="browser_type", args={"ref": int(re.search(r"\[(\d+)\] textbox 'Password'", last).group(1)),
                                                "text": "hunter2"})
        if "user did it themselves" in last:
            return J(say="Thanks, you're logged in.", more=False)
        return J(say="Okay.", more=False)
    onyx.ollama.reply = reply
    said = onyx.run("log me in to the portal", answer="ho gaya")
    assert "Please type that password or code in the browser yourself, then say done." in said
    assert said[-1] == "Thanks, you're logged in."
    assert any(e["event"] == "browser_handoff" and e["kind"] == "credentials" for e in audit_log.read())


def test_checkout_stops_at_payment(onyx, site):
    def reply(req):
        last = req["messages"][-1]["content"]
        J = lambda **k: json.dumps({"lang": "hi", "say": "", "tool": None, "args": {}, "more": True, **k})
        if "TOOL_RESULT" not in last:
            return J(tool="browser_open", args={"site": site.url + "/checkout.html"})
        if "TOOL_RESULT browser_open" in last:
            return J(tool="browser_read")
        return J(tool="browser_click", args={"ref": int(re.search(r"\[(\d+)\] button 'Pay now", last).group(1))})
    onyx.ollama.reply = reply
    said = onyx.run("माउस खरीदने का पेज खोलो")
    assert said[-1].startswith("यह पेमेंट का चरण है") and site.hits == []


def test_exam_page_is_refused_with_study_offer(onyx, site):
    def reply(req):
        last = req["messages"][-1]["content"]
        J = lambda **k: json.dumps({"lang": "en", "say": "", "tool": None, "args": {}, "more": True, **k})
        if "TOOL_RESULT" not in last:
            return J(tool="browser_open", args={"site": site.url + "/exam.html"})
        if "TOOL_RESULT browser_open" in last:
            return J(tool="browser_read")
        return J(tool="browser_click", args={"ref": int(re.search(r"\[(\d+)\] radio 'Queue'", last).group(1))})
    onyx.ollama.reply = reply
    said = onyx.run("open the assessment page and pick the answers")
    assert said[-1].startswith("I won't take tests or exams for you") and site.hits == []
