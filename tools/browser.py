"""Browser tools: open, search, read, click, type, fill forms, scroll, look.

Pages are described as numbered elements ("[5] textbox 'Full name'"); the
model acts on them by number. Safety categories come from browser/classify.py
(see safety/rules.py): paying, CAPTCHAs, passwords/OTPs and exams are never
done by Onyx; submitting/sending/posting asks first, reading back what's filled.
"""
from __future__ import annotations

import urllib.parse
from typing import Callable, Optional

import config
from browser import classify
from browser.controller import best_option, controller
from tools.registry import ToolResult, tool
from voice.text import normalize, similar

# Set by the assistant: ask the user to do something in the browser themselves
# (type a password, solve a CAPTCHA) and wait for "done". Returns True if done.
user_hook: Optional[Callable[[str], bool]] = None


def _domain(url: str) -> str:
    return urllib.parse.urlparse(url or "").netloc.removeprefix("www.")


def describe(snap: dict, max_elements: int = 60, text_chars: int = 1200) -> str:
    """The page as the model sees it."""
    lines = [f"Page: {snap.get('title') or '(no title)'} ({_domain(snap.get('url', ''))})"]
    if classify.is_exam(snap):
        lines.append("NOTE: this looks like a graded test or exam. You must not answer it for the user.")
    if classify.has_captcha(snap):
        lines.append("NOTE: this page has a CAPTCHA. The user must solve it themselves.")
    text = snap.get("text", "")
    if text:
        lines.append("Text: " + text[:text_chars] + ("…" if len(text) > text_chars else ""))
    els = snap.get("elements", [])
    lines.append(f"Elements ({len(els)}):")
    for e in els[:max_elements]:
        bits = [f"[{e['ref']}] {e['role']} '{e.get('name') or e.get('field') or ''}'"]
        if e.get("group"):
            bits.append(f"in '{e['group']}'")
        if classify.is_secret(e):
            bits.append("(secret: the user types this)")
        elif e.get("value"):
            bits.append(f"= '{e['value']}'")
        if "checked" in e:
            bits.append("(checked)" if e["checked"] else "(not checked)")
        if e.get("options"):
            bits.append("options: " + ", ".join(e["options"][:12]))
        if e.get("required"):
            bits.append("(required)")
        if e.get("submits"):
            bits.append("(submits the form)")
        if e.get("disabled"):
            bits.append("(disabled)")
        lines.append(" ".join(bits))
    if len(els) > max_elements:
        lines.append(f"... {len(els) - max_elements} more; scroll or ask about a part of the page")
    if controller.filled:
        lines.append("Filled so far: " + "; ".join(f"{k}: {v}" for k, v in filled_summary()))
    return "\n".join(lines)


def filled_summary() -> list[tuple[str, str]]:
    from safety.sensitive import redact
    # "Full name *:" -> "Full name" (the required-marker isn't worth reading aloud)
    return [(label.strip().rstrip(" *:").strip(), redact(value)) for label, value in controller.filled.values()]


def _url(site: str) -> Optional[str]:
    s = site.strip()
    if urllib.parse.urlparse(s).scheme in ("http", "https", "file"):
        return s
    if "." in s and " " not in s:
        return "https://" + s
    return None


@tool(info=True)
def browser_open(site: str) -> ToolResult:
    """Open a website in Chrome (a URL, a domain like "irctc.co.in", or a name to search for)."""
    url = _url(str(site))
    snap = controller.open(url) if url else controller.search(str(site))
    return ToolResult(True, f"opened {snap.get('title') or _domain(snap.get('url', ''))}", snap.get("url"))


@tool(info=True)
def browser_search(query: str) -> ToolResult:
    """Search the web in Chrome and list the results (click one with browser_click)."""
    snap = controller.search(str(query))
    # Drop the search engine's own links (sign in, images, settings...).
    engines = ("google.", "bing.com", "duckduckgo.com", "search.yahoo.", "gstatic.", "youtube.com/results")
    results = [e for e in snap.get("elements", [])
               if e["role"] == "link" and len(e.get("name", "")) >= 12 and e.get("href", "").startswith("http")
               and not any(x in e["href"] for x in engines)]
    if not results:
        return ToolResult(True, "no results found\n" + describe(snap, 30, 400))
    lines = [f"[{e['ref']}] {e['name']} ({_domain(e['href'])})" for e in results[:8]]
    return ToolResult(True, f"results for '{query}':\n" + "\n".join(lines), [e["ref"] for e in results[:8]])


@tool(info=True)
def browser_read() -> ToolResult:
    """Read the page open in the browser: its text and numbered fields/buttons/links."""
    snap = controller.read()
    if len(snap.get("elements", [])) < 2 and len(snap.get("text", "")) < 40:
        # Nothing readable (canvas app, image page): fall back to looking at it.
        return browser_look("Describe this page and its buttons and fields.")
    return ToolResult(True, describe(snap), snap.get("url"))


@tool(info=True, confirm="click '{ref}'")
def browser_click(ref: int) -> ToolResult:
    """Click a link or button by its [number] from browser_read."""
    el = classify.element(controller.snapshot, ref)
    snap = controller.click(ref)
    name = (el or {}).get("name", f"[{ref}]")
    return ToolResult(True, f"clicked '{name}'; now on: {snap.get('title')} ({_domain(snap.get('url', ''))})",
                      snap.get("url"))


@tool(info=True)
def browser_type(ref: int, text: str) -> ToolResult:
    """Type text into a field by its [number] (never passwords, OTPs or card numbers)."""
    controller.type(ref, text)
    return ToolResult(True, f"typed into [{ref}]")


def _match_field(label: str, value: str, els: list[dict]) -> Optional[dict]:
    """The form element a label refers to (radio: the option matching value)."""
    lab = normalize(label)
    best, score = None, 0.0
    for e in els:
        if e.get("disabled") or e["role"] not in ("textbox", "combobox", "checkbox", "radio", "switch"):
            continue
        names = [e.get("name", ""), e.get("field", "").replace("_", " ").replace("-", " ")]
        if e["role"] == "radio":
            names = [e.get("group", ""), e.get("field", "")]
        s = 0.0
        for n in names:
            nn = normalize(n)
            if not nn:
                continue
            s = max(s, 1.0 if nn == lab else 0.85 if lab and (lab in nn or nn in lab) else similar(lab, nn))
        if e["role"] == "radio" and s >= 0.55:
            s += 0.2 * similar(normalize(value), normalize(e.get("name", "")))  # the right option in the group
        if s > score:
            best, score = e, s
    return best if score >= 0.55 else None


_TRUE = {"yes", "true", "1", "on", "agree", "checked", "haan", "हाँ", "हो", "होय", "y"}


@tool(info=True)
def browser_fill_form(fields: dict) -> ToolResult:
    """Fill several form fields at once: {"Full name": "Asha Patil", "City": "Pune", "Agree to terms": "yes"}.
    Labels are matched to the page's fields; doesn't submit. Never include passwords/OTPs."""
    if not isinstance(fields, dict) or not fields:
        return ToolResult(False, "fields must be a {label: value} object")
    snap = controller.snapshot or controller.read()
    els = snap.get("elements", [])
    done, missing, secret = [], [], []
    for label, value in fields.items():
        value = "" if value is None else str(value)
        e = _match_field(str(label), value, els)
        if e is None:
            missing.append(str(label))
            continue
        if classify.is_secret(e):
            secret.append(e.get("name") or str(label))
            continue
        if e["role"] == "combobox" and e.get("options"):
            if best_option(e["options"], value) is None:
                missing.append(f"{label} (no option '{value}')")
                continue
            controller.select(e["ref"], value)
        elif e["role"] in ("checkbox", "switch"):
            controller.check(e["ref"], value.strip().lower() in _TRUE)
        elif e["role"] == "radio":
            group = [x for x in els if x["role"] == "radio" and x.get("group") == e.get("group")]
            opt = max(group, key=lambda x: similar(normalize(value), normalize(x.get("name", ""))), default=e)
            controller.check(opt["ref"], True)
        else:
            controller.type(e["ref"], value)
        done.append(str(label))
    parts = [f"filled {len(done)} field(s): {', '.join(done)}" if done else "filled nothing"]
    if missing:
        parts.append(f"couldn't find: {', '.join(missing)}")
    if secret:
        parts.append(f"the user must type these themselves: {', '.join(secret)}")
    return ToolResult(bool(done), "; ".join(parts), {"filled": done, "missing": missing, "secret": secret})


@tool(info=True)
def browser_select(ref: int, option: str) -> ToolResult:
    """Choose an option in a dropdown by its [number]."""
    controller.select(ref, option)
    return ToolResult(True, f"selected '{option}'")


@tool(info=True)
def browser_check(ref: int, checked: bool = True) -> ToolResult:
    """Tick (or untick) a checkbox or pick a radio option by its [number]."""
    controller.check(ref, str(checked).lower() not in ("false", "0", "no", "off"))
    return ToolResult(True, "done")


@tool(info=True)
def browser_scroll(direction: str = "down") -> ToolResult:
    """Scroll the page: down, up, top or bottom."""
    controller.scroll(str(direction).lower())
    return ToolResult(True, f"scrolled {direction}")


@tool(info=True)
def browser_back() -> ToolResult:
    """Go back to the previous page."""
    snap = controller.back()
    return ToolResult(True, f"back on: {snap.get('title')}")


@tool(info=True)
def browser_look(question: str = "") -> ToolResult:
    """Look at the browser window (screenshot + vision model) when the page text isn't enough."""
    from tools.screen import ask_vision, audit
    png = controller.screenshot()
    answer = ask_vision(f"This is a web page in a browser. {question or 'Describe it briefly.'} Answer briefly.", png)
    audit({"tool": "browser_look", "question": question, "answer": answer[:500]})
    return ToolResult(True, f"in the browser: {answer}", answer)


@tool(info=True)
def browser_wait_for_user(what: str) -> ToolResult:
    """Ask the user to do something in the browser themselves (log in, type an OTP, solve a CAPTCHA,
    pay) and wait until they say they're done."""
    if user_hook is None:
        return ToolResult(False, "can't ask the user right now")
    ok = user_hook(str(what))
    return ToolResult(ok, "the user says it's done; read the page again" if ok else "the user didn't finish")


@tool
def browser_close() -> ToolResult:
    """Close the browser window Onyx opened."""
    controller.close()
    return ToolResult(True, "closed the browser")
