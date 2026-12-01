"""Onyx dashboard: a page in your browser that shows what Onyx is doing and lets you control it.

- Live activity: what it heard, the commands, the tools it ran, what it said.
- Errors and warnings, as they happen.
- Status: listening / thinking / speaking, the brain and speech models, uptime.
- Controls: pause / resume, stop everything, send a command (or answer its yes/no
  question), Fix Onyx, open the logs.

It's served by Onyx itself, only on this PC (127.0.0.1), and every request needs a
secret token that only that page has (a new one each start), so websites and other
computers can't read it or send commands. Open it from the tray or the circle's menu
(Dashboard), the "Onyx Dashboard" shortcut, or http://127.0.0.1:8765/.
"""
from __future__ import annotations

import json
import logging
import secrets
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional

import config

log = logging.getLogger("onyx.dashboard")

_KINDS = (("heard [", "heard"), ("command [", "command"), ("said: ", "said"), ("tool ", "tool"),
          ("blocked ", "tool"), ("confirm ", "tool"), ("status: ", "status"), ("wake word", "heard"))


def _kind(record: logging.LogRecord, msg: str) -> str:
    if record.levelno >= logging.ERROR:
        return "error"
    if record.levelno >= logging.WARNING:
        return "warning"
    for prefix, kind in _KINDS:
        if msg.startswith(prefix):
            return kind
    return "info"


class ActivityLog(logging.Handler):
    """Keeps the latest log lines (secrets already redacted) for the dashboard."""

    def __init__(self, size: int = 600):
        super().__init__(level=logging.INFO)
        self.events: deque = deque(maxlen=size)
        self.next_id = 1
        self.errors = 0
        self.warnings = 0
        self._lock = threading.Lock()
        from safety.sensitive import redact

        class _Redact(logging.Filter):  # card numbers, OTPs, keys never reach the page
            def filter(self, record):
                try:
                    record.msg, record.args = redact(record.getMessage()), ()
                except Exception:
                    pass
                return True
        self.addFilter(_Redact())

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
            if record.exc_info and record.levelno >= logging.ERROR:
                import traceback
                msg += "\n" + "".join(traceback.format_exception(*record.exc_info)[-3:]).rstrip()
        except Exception:
            return
        kind = _kind(record, msg)
        with self._lock:
            self.events.append({"id": self.next_id, "t": record.created, "kind": kind,
                                "source": record.name.replace("onyx.", ""), "text": msg[:2000]})
            self.next_id += 1
            if kind == "error":
                self.errors += 1
            elif kind == "warning":
                self.warnings += 1

    def since(self, last_id: int) -> list[dict]:
        with self._lock:
            return [e for e in self.events if e["id"] > last_id]


activity = ActivityLog()


class Controls:
    """What the dashboard's buttons do (kept apart from HTTP so it can be tested)."""

    def __init__(self, state, submit: Optional[Callable[[str], None]] = None,
                 on_stop: Optional[Callable[[], None]] = None, on_fix: Optional[Callable[[], None]] = None,
                 info: Optional[Callable[[], dict]] = None):
        self.state, self.submit, self.on_stop, self.on_fix = state, submit, on_stop, on_fix
        self.info = info or (lambda: {})
        self.started = time.time()

    def snapshot(self, since: int = 0) -> dict:
        s = self.state
        return {
            "mode": "paused" if s.paused else s.mode,
            "status": s.status.lstrip("! "),
            "problem": s.status.startswith("!"),
            "paused": s.paused,
            "uptime": int(time.time() - self.started),
            "errors": activity.errors,
            "warnings": activity.warnings,
            "brain": config.OLLAMA_MODEL,
            **self.info(),
            "events": activity.since(since),
        }

    def act(self, action: str, text: str = "") -> tuple[bool, str]:
        if action == "pause":
            self.state.paused = True
            log.info("paused from the dashboard")
        elif action == "resume":
            self.state.paused = False
            log.info("resumed from the dashboard")
        elif action == "stop":
            if self.on_stop:
                self.on_stop()
        elif action == "command":
            text = " ".join(str(text).split())[:500]
            if not text:
                return False, "type a command"
            if self.submit is None:
                return False, "Onyx is still starting"
            self.submit(text)
        elif action == "fix":
            if self.on_fix:
                self.on_fix()
        elif action == "logs":
            from desktop.tray import open_folder
            open_folder(config.LOG_DIR)
        elif action == "clear":
            activity.errors = activity.warnings = 0
        else:
            return False, f"unknown action {action!r}"
        return True, "ok"


class Dashboard:
    def __init__(self, controls: Controls, port: Optional[int] = None):
        self.controls = controls
        self.token = secrets.token_urlsafe(24)
        self.port = config.DASHBOARD_PORT if port is None else port
        self.server: Optional[ThreadingHTTPServer] = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def start(self) -> bool:
        handler = _make_handler(self)
        for port in (self.port, 0):  # the usual port, or any free one if it's taken
            try:
                self.server = ThreadingHTTPServer(("127.0.0.1", port), handler)
                break
            except OSError:
                continue
        if self.server is None:
            return False
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.25},
                         name="dashboard", daemon=True).start()
        log.info("dashboard at http://127.0.0.1:%d", self.port)
        return True

    def open(self) -> None:
        import webbrowser
        webbrowser.open(self.url)

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()


def _make_handler(dash: Dashboard):
    page = (Path(__file__).with_name("dashboard.html")).read_text(encoding="utf-8")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _host_ok(self) -> bool:
            # Only this PC by name: blocks "DNS rebinding" from websites.
            host = self.headers.get("Host", "")
            return host in (f"127.0.0.1:{dash.port}", f"localhost:{dash.port}")

        def _token_ok(self) -> bool:
            return secrets.compare_digest(self.headers.get("X-Onyx-Token", ""), dash.token)

        def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, b'{"error":"forbidden"}')
            path, _, query = self.path.partition("?")
            if path == "/":
                # Websites can't read this page (another origin), and the Host check stops DNS
                # rebinding, so the token in it stays on this PC; the API needs that token.
                return self._send(200, page.replace("__TOKEN__", dash.token).encode("utf-8"),
                                  "text/html; charset=utf-8")
            if path == "/api/state":
                if not self._token_ok():
                    return self._send(403, b'{"error":"forbidden"}')
                since = 0
                for p in query.split("&"):
                    if p.startswith("since="):
                        try:
                            since = int(p[6:])
                        except ValueError:
                            pass
                return self._send(200, json.dumps(dash.controls.snapshot(since), ensure_ascii=False).encode())
            return self._send(404, b'{"error":"not found"}')

        def do_POST(self):
            if not (self._host_ok() and self._token_ok()) or self.path != "/api/action":
                return self._send(403, b'{"error":"forbidden"}')
            try:
                n = min(int(self.headers.get("Content-Length", "0")), 10_000)
                data = json.loads(self.rfile.read(n) or b"{}")
                ok, msg = dash.controls.act(str(data.get("action", "")), str(data.get("text", "")))
            except (ValueError, TypeError) as e:
                ok, msg = False, str(e)
            return self._send(200 if ok else 400, json.dumps({"ok": ok, "message": msg}).encode())

    return Handler
