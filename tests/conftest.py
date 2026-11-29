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
    return tmp_path


class FakeOllama:
    """A real HTTP server speaking enough of the Ollama API for tests.

    `reply` is the full JSON text the model "writes"; it is streamed in
    small chunks like the real thing.
    """

    def __init__(self):
        self.reply = '{"lang": "en", "say": "Hello.", "tool": null, "args": {}}'
        self.chunk = 7
        self.models = [config.OLLAMA_MODEL]
        self.requests = []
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
                outer.requests.append(data)
                if data.get("model") not in outer.models:
                    self.send_response(404)
                    self.end_headers()
                    self.wfile.write(b'{"error":"model not found"}')
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                text = outer.reply
                for i in range(0, len(text), outer.chunk):
                    line = {"message": {"role": "assistant", "content": text[i:i + outer.chunk]}, "done": False}
                    self.wfile.write((json.dumps(line) + "\n").encode())
                    self.wfile.flush()
                self.wfile.write((json.dumps({"message": {"content": ""}, "done": True}) + "\n").encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()


@pytest.fixture
def ollama():
    srv = FakeOllama()
    yield srv
    srv.close()


@pytest.fixture
def launched(monkeypatch):
    """Capture app launches instead of starting real programs."""
    import tools
    calls = []
    monkeypatch.setattr(tools, "launcher", calls.append)
    return calls
