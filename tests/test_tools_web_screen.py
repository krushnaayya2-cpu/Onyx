import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

import config
from tools import TOOLS, run_tool, screen, system, web

DDG = """
<div class="result results_links"><div class="links_main">
<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fen.wikipedia.org%2Fwiki%2FPune&amp;rut=abc">Pune - <b>Wikipedia</b></a>
<a class="result__snippet" href="#">Pune is a city in <b>Maharashtra</b>, India.</a></div></div>
<div class="result result--ad"><a class="result__a" href="https://duckduckgo.com/y.js?ad_provider=x">Cheap flights</a></div>
<div class="result"><a class="result__a" href="https://www.punetourism.com/">Pune Tourism</a>
<div class="result__snippet">Places to visit.</div></div>
"""

PAGE = """<html><head><title>Pune - Wikipedia</title><script>var x = "SECRET";</script></head>
<body><nav>Main menu Login</nav><h1>Pune</h1><p>Pune is the second largest city in Maharashtra.</p>
<style>.a{}</style><footer>Privacy policy</footer></body></html>"""


@pytest.fixture
def site(monkeypatch):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, body, ctype="text/html; charset=utf-8"):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body.encode())

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            self.server.posted = self.rfile.read(n).decode()
            self._send(DDG)

        def do_GET(self):
            self._send(PAGE if self.path != "/file.zip" else "PK", "text/html" if self.path != "/file.zip"
                       else "application/zip")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    monkeypatch.setattr(config, "WEB_SEARCH_URL", url + "/html/")
    yield url
    srv.shutdown()


def test_parse_ddg_results_skips_ads_and_unwraps_links():
    r = web.parse_results(DDG)
    assert [x["url"] for x in r] == ["https://en.wikipedia.org/wiki/Pune", "https://www.punetourism.com/"]
    assert r[0]["title"] == "Pune - Wikipedia" and r[0]["snippet"] == "Pune is a city in Maharashtra, India."


def test_web_search(site):
    r = run_tool("web_search", {"query": "pune"})
    assert r.ok and TOOLS["web_search"].info
    assert "Pune - Wikipedia (en.wikipedia.org): Pune is a city" in r.message


def test_read_webpage_keeps_text_drops_scripts_and_menus(site):
    r = run_tool("read_webpage", {"url": site + "/wiki/Pune"})
    assert r.ok and "second largest city" in r.message
    assert "SECRET" not in r.message and "Main menu" not in r.message and "Privacy" not in r.message
    assert not run_tool("read_webpage", {"url": site + "/file.zip"}).ok


def test_read_webpage_refuses_local_files():
    assert not run_tool("read_webpage", {"url": "file:///C:/Windows/win.ini"}).ok


def test_open_website(site, launched):
    assert run_tool("open_website", {"site": "wikipedia.org"}).ok
    assert run_tool("open_website", {"site": "pune tourism"}).ok  # top search result
    assert launched == ["https://wikipedia.org", "https://en.wikipedia.org/wiki/Pune"]


@pytest.fixture
def screen_rig(ollama, monkeypatch):
    monkeypatch.setattr(config, "OLLAMA_URL", ollama.url)
    monkeypatch.setattr(config, "VISION_MODEL", config.OLLAMA_MODEL)  # the fake knows this model
    monkeypatch.setattr(system, "grabber", lambda: Image.new("RGB", (2560, 1440), "white"))
    return ollama


def test_describe_screen_sends_scaled_screenshot(screen_rig):
    screen_rig.reply = "Notepad is open with a shopping list."
    r = run_tool("describe_screen", {})
    assert r.ok and "shopping list" in r.message and TOOLS["describe_screen"].info
    req = screen_rig.requests[-1]
    assert req["stream"] is False and len(req["messages"][0]["images"]) == 1
    logged = (config.LOG_DIR / "computer_use.jsonl").read_text(encoding="utf-8")
    assert '"describe_screen"' in logged and "[1280, 720]" in logged


def test_click_on_scales_coordinates_asks_and_logs(screen_rig, win, monkeypatch):
    monkeypatch.setattr(config, "SCREEN_CLICK_CONFIRM", True)
    screen_rig.reply = json.dumps({"found": True, "x": 640, "y": 360, "label": "Save button"})
    assert not run_tool("click_on", {"target": "the Save button"}).ok  # not confirmed
    assert win.calls == []
    r = run_tool("click_on", {"target": "the Save button"}, confirm=lambda *a: True)
    assert r.ok and win.calls == [("click", 1280, 720)]  # 640,360 on the 1280px image -> 2560px screen
    lines = (config.LOG_DIR / "computer_use.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[-1])["tool"] == "click_on"


def test_click_on_not_found_does_not_click(screen_rig, win, monkeypatch):
    monkeypatch.setattr(config, "SCREEN_CLICK_CONFIRM", False)
    for reply in ['{"found": false}', '{"found": true, "x": 99999, "y": 5}', "not json"]:
        screen_rig.reply = reply
        assert not run_tool("click_on", {"target": "unicorn"}).ok
    assert win.calls == []


def test_vision_model_missing_is_clear(screen_rig, monkeypatch):
    monkeypatch.setattr(config, "VISION_MODEL", "nope:1b")
    r = run_tool("describe_screen", {})
    assert not r.ok and "ollama pull" in r.message
