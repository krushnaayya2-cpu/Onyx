"""The browser: one thread owns Playwright (its API isn't thread-safe) and runs
jobs that tools hand it.

Chrome runs with a dedicated Onyx profile (BROWSER_PROFILE_DIR). Since Chrome
136, Chrome refuses automation of your everyday default profile (a security
measure against cookie theft), so you sign in to your sites once in the Onyx
profile and it stays signed in from then on.
"""
from __future__ import annotations

import logging
import queue
import threading
import urllib.parse
from concurrent.futures import Future
from pathlib import Path
from typing import Any, Callable, Optional

import config
from browser import classify
from safety import audit_log
from safety.sensitive import redact

log = logging.getLogger("onyx.browser")

_JS = (Path(__file__).with_name("snapshot.js")).read_text(encoding="utf-8")


class BrowserError(RuntimeError):
    pass


class Browser:
    def __init__(self):
        self._jobs: "queue.Queue[tuple[Callable, Future]]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._pw = None
        self._context = None
        self.page = None
        self.snapshot: Optional[dict] = None  # last page snapshot (read by the safety rules)
        self.filled: dict[int, tuple[str, str]] = {}  # ref -> (label, value) typed on this page
        self.on_activity: Callable[[bool], None] = lambda busy: None  # orb "working" state
        self.narrate: Callable[[str], None] = lambda key, **kw: None

    # --- thread plumbing ---------------------------------------------------------
    def call(self, fn: Callable[[], Any], timeout: float = 90) -> Any:
        """Run fn on the browser thread and return its result."""
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="browser", daemon=True)
            self._thread.start()
        fut: Future = Future()
        self._jobs.put((fn, fut))
        self.on_activity(True)
        try:
            return fut.result(timeout=timeout)
        finally:
            self.on_activity(False)

    def _run(self) -> None:
        while True:
            fn, fut = self._jobs.get()
            if fn is None:
                break
            try:
                fut.set_result(fn())
            except Exception as e:  # report to the caller; keep the thread alive
                fut.set_exception(e)
        self._shutdown()

    def _ensure(self):
        """Start Chrome (or recover if the user closed it)."""
        if self.page is not None:
            try:
                if not self.page.is_closed():
                    return self.page
            except Exception:
                pass
            pages = [p for p in (self._context.pages if self._context else []) if not p.is_closed()]
            if pages:
                self.page = pages[-1]
                return self.page
            self._shutdown()
        from playwright.sync_api import sync_playwright
        if self._pw is None:
            self._pw = sync_playwright().start()
        profile = Path(config.BROWSER_PROFILE_DIR)
        profile.mkdir(parents=True, exist_ok=True)
        opts: dict = {"headless": config.BROWSER_HEADLESS, "no_viewport": not config.BROWSER_HEADLESS,
                      "args": ["--start-maximized"]}
        if config.BROWSER_EXECUTABLE:
            opts["executable_path"] = config.BROWSER_EXECUTABLE
        elif config.BROWSER_CHANNEL:
            opts["channel"] = config.BROWSER_CHANNEL
        try:
            self._context = self._pw.chromium.launch_persistent_context(str(profile), **opts)
        except Exception as e:
            if "channel" in opts:  # Chrome not installed: try Playwright's own Chromium
                log.warning("couldn't start %s (%s); trying bundled Chromium", opts.pop("channel"), e)
                self._context = self._pw.chromium.launch_persistent_context(str(profile), **opts)
            else:
                raise
        self._context.set_default_timeout(config.BROWSER_TIMEOUT_MS)
        self.page = self._context.pages[0] if self._context.pages else self._context.new_page()
        return self.page

    def _shutdown(self) -> None:
        for obj in (self._context,):
            try:
                if obj:
                    obj.close()
            except Exception:
                pass
        self._context = self.page = None

    def close(self) -> None:
        if self._thread and self._thread.is_alive():
            self.call(self._shutdown, timeout=20)

    # --- helpers (browser thread only) ----------------------------------------------
    def _snap(self) -> dict:
        page = self._ensure()
        try:
            page.wait_for_load_state("domcontentloaded", timeout=config.BROWSER_TIMEOUT_MS)
        except Exception:
            pass
        snap = page.evaluate(_JS)
        if self.snapshot is None or snap.get("url") != self.snapshot.get("url"):
            self.filled = {}  # a new page: nothing filled yet
        self.snapshot = snap
        return snap

    def _locator(self, ref):
        page = self._ensure()
        loc = page.locator(f'[data-onyx-ref="{int(ref)}"]')
        if loc.count() == 0:
            raise BrowserError(f"element [{ref}] is not on the page any more; read the page again")
        return loc.first

    def _audit(self, action: str, **kw) -> None:
        url = (self.snapshot or {}).get("url", "")
        audit_log.write("browser", action=action, url=url, **{k: redact(str(v)) for k, v in kw.items()})

    # --- actions (called from tools; each runs on the browser thread) -------------------
    def open(self, url: str) -> dict:
        def job():
            page = self._ensure()
            page.goto(url, wait_until="domcontentloaded")
            snap = self._snap()
            self._audit("open", target=url)
            return snap
        return self.call(job)

    def search(self, query: str) -> dict:
        return self.open(config.BROWSER_SEARCH_URL.format(q=urllib.parse.quote_plus(query)))

    def read(self) -> dict:
        def job():
            snap = self._snap()
            self._audit("read")
            return snap
        return self.call(job)

    def click(self, ref) -> dict:
        def job():
            el = classify.element(self.snapshot, ref)
            loc = self._locator(ref)
            loc.scroll_into_view_if_needed()
            loc.click()
            self._audit("click", target=f"[{ref}] {el.get('name') if el else ''}")
            try:
                self.page.wait_for_load_state("domcontentloaded", timeout=config.BROWSER_TIMEOUT_MS)
            except Exception:
                pass
            return self._snap()
        return self.call(job)

    def type(self, ref, text: str) -> dict:
        def job():
            el = classify.element(self.snapshot, ref) or {}
            loc = self._locator(ref)
            loc.fill(str(text))
            self.filled[int(ref)] = (el.get("name") or el.get("field") or f"[{ref}]", str(text))
            self._audit("type", target=f"[{ref}] {el.get('name', '')}", value=text)
            return self._snap()
        return self.call(job)

    def select(self, ref, option: str) -> dict:
        def job():
            el = classify.element(self.snapshot, ref) or {}
            loc = self._locator(ref)
            choice = best_option(el.get("options") or [], str(option))
            if choice is None:
                raise BrowserError(f"'{option}' is not one of the options: {', '.join(el.get('options') or [])}")
            loc.select_option(label=choice)
            self.filled[int(ref)] = (el.get("name") or f"[{ref}]", choice)
            self._audit("select", target=f"[{ref}] {el.get('name', '')}", value=choice)
            return self._snap()
        return self.call(job)

    def check(self, ref, on: bool = True) -> dict:
        def job():
            el = classify.element(self.snapshot, ref) or {}
            loc = self._locator(ref)
            loc.check() if on else loc.uncheck()
            label = el.get("name") or f"[{ref}]"
            if el.get("role") == "radio" and el.get("group"):
                label = el["group"]
                self.filled = {k: v for k, v in self.filled.items() if v[0] != label}
                self.filled[int(ref)] = (label, el.get("name", ""))
            else:
                self.filled[int(ref)] = (label, "yes" if on else "no")
            self._audit("check", target=f"[{ref}] {label}", value=on)
            return self._snap()
        return self.call(job)

    def scroll(self, direction: str = "down") -> dict:
        def job():
            page = self._ensure()
            dy = {"down": 700, "up": -700, "top": -10**6, "bottom": 10**6}.get(direction, 700)
            page.mouse.wheel(0, dy)
            page.wait_for_timeout(300)
            self._audit("scroll", target=direction)
            return self._snap()
        return self.call(job)

    def back(self) -> dict:
        def job():
            self._ensure().go_back(wait_until="domcontentloaded")
            self._audit("back")
            return self._snap()
        return self.call(job)

    def screenshot(self) -> bytes:
        return self.call(lambda: self._ensure().screenshot(type="png"))


def best_option(options: list[str], wanted: str) -> Optional[str]:
    from voice.text import normalize, similar
    w = normalize(wanted)
    best, score = None, 0.0
    for o in options:
        n = normalize(o)
        s = 1.0 if n == w else (0.9 if w and (w in n or n in w) else similar(w, n))
        if s > score:
            best, score = o, s
    return best if score >= 0.6 else None


controller = Browser()
