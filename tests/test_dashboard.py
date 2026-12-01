"""The dashboard: live activity and errors, controls, and only for this PC."""
import json
import logging
import time
import urllib.error
import urllib.request

import pytest

from desktop import dashboard as dmod
from desktop.dashboard import Controls, Dashboard, activity
from state import State


@pytest.fixture
def dash():
    st = State()
    sent, stops, fixes = [], [], []
    d = Dashboard(Controls(st, submit=sent.append, on_stop=lambda: stops.append(1), on_fix=lambda: fixes.append(1),
                           info=lambda: {"speech": "whisper small on GPU"}), port=0)
    assert d.start()
    root = logging.getLogger()
    level = root.level
    root.setLevel(logging.INFO)  # as Onyx runs (main.setup_logging)
    root.addHandler(activity)
    yield d, st, sent, stops, fixes
    root.removeHandler(activity)
    root.setLevel(level)
    d.stop()


def _get(d, path, token=True, host=None):
    req = urllib.request.Request(f"http://127.0.0.1:{d.port}{path}")
    if token:
        req.add_header("X-Onyx-Token", d.token)
    if host:
        req.add_header("Host", host)
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, r.read().decode()


def _post(d, action, text="", token=None):
    req = urllib.request.Request(f"http://127.0.0.1:{d.port}/api/action", method="POST",
                                 data=json.dumps({"action": action, "text": text}).encode(),
                                 headers={"X-Onyx-Token": d.token if token is None else token,
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


def test_page_and_live_activity(dash):
    d, st, *_ = dash
    status, page = _get(d, "/", token=False)
    assert status == 200 and d.token in page and "Activity" in page
    st.status = "Loading speech recognition…"
    log = logging.getLogger("onyx.assistant")
    log.info("heard [en 0.98, 0.40s]: Onyx, open Notepad")
    log.info("command [voice/en]: open Notepad")
    logging.getLogger("onyx.tools").info("tool open_app({'name': 'notepad'}) -> True Opened Notepad")
    logging.getLogger("onyx.tts").info("said: Opening Notepad.")
    logging.getLogger("onyx.brain").warning("Ollama is slow")
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        logging.getLogger("onyx.assistant").exception("command failed: open Notepad")
    s = json.loads(_get(d, "/api/state?since=0")[1])
    kinds = [e["kind"] for e in s["events"]]
    for k in ("heard", "command", "tool", "said", "warning", "error"):
        assert k in kinds
    err = [e for e in s["events"] if e["kind"] == "error"][-1]
    assert "boom" in err["text"]  # the cause is shown, not just "failed"
    assert s["errors"] >= 1 and s["status"] == "Loading speech recognition…" and s["speech"] == "whisper small on GPU"
    newer = json.loads(_get(d, f"/api/state?since={s['events'][-1]['id']}")[1])
    assert newer["events"] == []  # only new lines each second


def test_controls(dash):
    d, st, sent, stops, fixes = dash
    assert _post(d, "pause")["ok"] and st.paused
    assert json.loads(_get(d, "/api/state")[1])["mode"] == "paused"
    assert _post(d, "resume")["ok"] and not st.paused
    assert _post(d, "command", "  open   notepad ")["ok"] and sent == ["open notepad"]
    assert _post(d, "stop")["ok"] and stops == [1]
    assert _post(d, "fix")["ok"] and fixes == [1]


def test_problems_are_marked(dash):
    d, st, *_ = dash
    st.status = "! Ollama is not running at http://localhost:11434. Right-click the circle > Fix Onyx."
    s = json.loads(_get(d, "/api/state")[1])
    assert s["problem"] and s["status"].startswith("Ollama is not running")


def test_no_token_no_access(dash):
    d, *_ = dash
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(d, "/api/state", token=False)
    assert e.value.code == 403
    with pytest.raises(urllib.error.HTTPError) as e:
        _post(d, "stop", token="guess")
    assert e.value.code == 403


def test_other_host_names_are_refused(dash):
    """A website that points its own name at 127.0.0.1 (DNS rebinding) gets nothing."""
    d, *_ = dash
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(d, "/", token=False, host=f"evil.example:{d.port}")
    assert e.value.code == 403


def test_secrets_never_reach_the_page(dash):
    d, *_ = dash
    logging.getLogger("onyx.assistant").info("heard [en 0.9, 1s]: my card is 4111 1111 1111 1111")
    s = json.loads(_get(d, "/api/state")[1])
    assert "4111 1111 1111 1111" not in json.dumps(s)


def test_empty_command_and_unknown_action(dash):
    d, *_ = dash
    for action, text in (("command", "   "), ("format_disk", "")):
        with pytest.raises(urllib.error.HTTPError) as e:
            _post(d, action, text)
        assert e.value.code == 400
