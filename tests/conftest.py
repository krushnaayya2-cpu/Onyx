import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402


@pytest.fixture(autouse=True)
def tmp_data(tmp_path, monkeypatch):
    """Every test gets its own data folder; the real one is never touched."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "onyx.db")
    monkeypatch.setattr(config, "LOG_DIR", tmp_path / "logs")
    # Settings are cached in memory and written into config: start every test from the defaults.
    import settings
    for name in ("VOICES", "TTS_RATE", "BARGE_IN", "CHIME", "AI_MONTHLY_BUDGET_USD", "WAKE_FUZZY", "DEFAULT_LANG",
                 "WHISPER_MODEL", "WHISPER_COMPUTE", "WHISPER_THREADS", "WAKE_GATE_MODEL", "OLLAMA_NUM_CTX", "ORB_FPS", "ORB_FPS_IDLE"):
        monkeypatch.setattr(config, name, getattr(config, name))
    # An assistant left over from an earlier test must not write a summary in the middle of a later one
    # (it would call a fake Ollama that has already stopped and hold the summary lock while it times out).
    monkeypatch.setattr(config, "SUMMARY_IDLE_SECONDS", 3600.0)
    from perf import hardware
    monkeypatch.setattr(hardware, "applied", set())
    monkeypatch.setattr(settings, "_values", {})
    monkeypatch.setattr(settings, "listeners", [])
    return tmp_path


# A tiny "meaning" space for tests: words that mean the same thing (in any
# language) share a direction, so search-by-meaning can be tested without a model.
CONCEPTS = [
    {"car", "vehicle", "गाड़ी", "गाडी", "कार", "swift", "bike", "scooter", "drive"},
    # (the fake has no grammar, so inflected forms like बहिणीचं are listed; a real model doesn't need that)
    {"sister", "बहन", "बहीण", "बहिणीचं", "बहिणीचे", "sibling", "priya", "family"},
    {"vegetarian", "शाकाहारी", "food", "eat", "meat", "diet", "खाना", "जेवण"},
    {"doctor", "dentist", "डॉक्टर", "appointment", "clinic", "hospital"},
    {"birthday", "जन्मदिन", "वाढदिवस", "born", "anniversary"},
    {"wifi", "password", "router", "internet", "network"},
    {"office", "work", "job", "ऑफिस", "company", "boss", "manager"},
    {"medicine", "दवाई", "औषध", "tablet", "pills"},
]


def fake_embedding(text: str) -> list:
    import re as _re
    words = [w for w in _re.split(r"[\s,.!?'’:;।]+", text.lower()) if w]
    v = [0.0] * (len(CONCEPTS) + 1)
    for w in words:
        for i, c in enumerate(CONCEPTS):
            if w in c or w.rstrip("s") in c:
                v[i] += 1.0
    v[-1] = 0.15  # a little shared direction, like real embeddings have
    return v


class FakeOllama:
    """A real HTTP server speaking enough of the Ollama API for tests.

    `reply` is the full JSON text the model "writes"; it is streamed in
    small chunks like the real thing.
    """

    def __init__(self):
        self.reply = '{"lang": "en", "say": "Hello.", "tool": null, "args": {}}'
        self.replies = []  # if set, used one per request (multi-step tests)
        self.delay = 0.0  # seconds per chat request, like a real model thinking
        self.chunk = 7
        self.models = [config.OLLAMA_MODEL]
        self.requests = []
        self.embed_requests = []
        self.embed_models = [config.EMBED_MODEL]
        self.pulled = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                body = json.dumps({"models": [{"name": m} for m in outer.models]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/embed":
                    outer.embed_requests.append(data)
                    if data.get("model") not in outer.embed_models:
                        self.send_response(404)
                        self.end_headers()
                        self.wfile.write(b'{"error":"model not found, try pulling it first"}')
                        return
                    body = json.dumps({"embeddings": [fake_embedding(t) for t in data["input"]]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path == "/api/pull":  # downloads the model, with progress lines like Ollama
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson")
                    self.end_headers()
                    for line in ({"status": "pulling manifest"}, {"status": "downloading", "total": 100,
                                 "completed": 50}, {"status": "success"}):
                        self.wfile.write((json.dumps(line) + "\n").encode())
                    outer.models.append(data["model"])
                    outer.pulled.append(data["model"])
                    return
                outer.requests.append(data)
                if outer.delay:
                    import time as _t
                    _t.sleep(outer.delay)
                if data.get("model") not in outer.models:
                    self.send_response(404)
                    self.end_headers()
                    self.wfile.write(b'{"error":"model not found"}')
                    return
                text = outer.replies.pop(0) if outer.replies else outer.reply
                if callable(text):  # a scripted "brain" that looks at the conversation so far
                    text = text(data)
                if data.get("stream") is False:  # e.g. vision calls
                    body = json.dumps({"message": {"role": "assistant", "content": text}, "done": True}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                for i in range(0, len(text), outer.chunk):
                    line = {"message": {"role": "assistant", "content": text[i:i + outer.chunk]}, "done": False}
                    self.wfile.write((json.dumps(line) + "\n").encode())
                    self.wfile.flush()
                self.wfile.write((json.dumps({"message": {"content": ""}, "done": True}) + "\n").encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self):
        self.server.shutdown()


@pytest.fixture
def ollama():
    srv = FakeOllama()
    yield srv
    srv.close()


@pytest.fixture
def launched(monkeypatch):
    """Capture app/file/URL launches instead of starting real programs."""
    import tools.apps
    calls = []
    monkeypatch.setattr(tools.apps, "launcher", calls.append)
    monkeypatch.setattr(config, "ALLOW_START_MENU_APPS", False)  # only the allowlist, unless a test adds some
    return calls


class FakeWin:
    """Stands in for tools.winapi: a list of windows and a log of every call."""

    def __init__(self):
        from tools.winapi import Window
        self.Window = Window
        self.windows = []
        self.fg = None
        self.calls = []

    def add(self, hwnd, title, exe):
        self.windows.append(self.Window(hwnd, title, 1000 + hwnd, exe))
        if self.fg is None:
            self.fg = hwnd

    def install(self, monkeypatch):
        from tools import winapi
        rec = lambda name: (lambda *a: self.calls.append((name, *a)))
        monkeypatch.setattr(winapi, "list_windows", lambda: list(self.windows))
        monkeypatch.setattr(winapi, "foreground", lambda: self.fg)
        monkeypatch.setattr(winapi, "work_area", lambda h: (0, 0, 1920, 1040))
        for name in ("show", "close", "focus", "move", "press", "combo", "click", "lock", "sleep"):
            monkeypatch.setattr(winapi, name, rec(name))
        return self


@pytest.fixture
def win(monkeypatch):
    return FakeWin().install(monkeypatch)


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A fake user folder with the usual subfolders; Onyx's 'home' for file tools."""
    from tools import paths, winapi
    h = tmp_path / "home"
    for d in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"):
        (h / d).mkdir(parents=True)
    monkeypatch.setattr(paths, "home", lambda: h)
    monkeypatch.setattr(winapi, "known_folder", lambda name: None)
    monkeypatch.setattr(config, "WRITE_ROOTS", [])
    return h
