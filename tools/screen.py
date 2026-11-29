"""See the screen with a vision model, and click things by sight.

This is the fallback when no direct tool exists ("click the blue Save button").
Every look and click is written to data/logs/computer_use.jsonl.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import time

import requests

import config
from tools import system, winapi
from tools.registry import ToolResult, tool

log = logging.getLogger("onyx.tools.screen")


def audit(entry: dict) -> None:
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    entry = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), **entry}
    with open(config.LOG_DIR / "computer_use.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _shot() -> tuple[bytes, float, tuple[int, int]]:
    """Primary-screen screenshot as PNG, scaled down; returns (png, scale, size)."""
    from PIL import Image
    img = system.grabber()
    w, h = img.size
    scale = min(1.0, config.VISION_MAX_SIDE / max(w, h))
    if scale < 1.0:
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue(), scale, img.size


def ask_vision(prompt: str, png: bytes, json_mode: bool = False) -> str:
    body = {
        "model": config.VISION_MODEL,
        "messages": [{"role": "user", "content": prompt, "images": [base64.b64encode(png).decode()]}],
        "stream": False,
        "keep_alive": config.OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.1},
    }
    if json_mode:
        body["format"] = "json"
    try:
        r = requests.post(f"{config.OLLAMA_URL.rstrip('/')}/api/chat", json=body, timeout=120)
    except requests.ConnectionError as e:
        raise RuntimeError("Ollama is not running") from e
    if r.status_code == 404:
        raise RuntimeError(f"vision model not installed; run: ollama pull {config.VISION_MODEL}")
    r.raise_for_status()
    return r.json().get("message", {}).get("content", "").strip()


@tool(info=True)
def describe_screen(question: str = "") -> ToolResult:
    """Look at the screen and describe it, or answer a question about what is on it."""
    png, _scale, size = _shot()
    prompt = (f"This is a screenshot of a Windows PC. {question.strip()} Answer briefly."
              if question.strip() else
              "This is a screenshot of a Windows PC. Briefly describe what is on the screen: which app is in "
              "front and the main things visible. Two or three sentences.")
    answer = ask_vision(prompt, png)
    audit({"tool": "describe_screen", "question": question, "size": size, "answer": answer[:500]})
    return ToolResult(True, f"on screen: {answer}", answer)


def locate(target: str) -> tuple[int, int, str]:
    """Screen coordinates of a UI element, found by the vision model."""
    png, scale, (w, h) = _shot()
    prompt = (f"Find this on the screenshot: \"{target}\". The image is {w}x{h} pixels. "
              'Reply with JSON only: {"found": true or false, "x": centre x in pixels, '
              '"y": centre y in pixels, "label": "what you found"}')
    raw = ask_vision(prompt, png, json_mode=True)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = {}
    audit({"tool": "locate", "target": target, "size": [w, h], "answer": raw[:300]})
    if not data.get("found"):
        raise LookupError(f"I can't see '{target}' on the screen")
    try:
        x, y = float(data["x"]), float(data["y"])
    except (KeyError, TypeError, ValueError) as e:
        raise LookupError("the vision model gave no position") from e
    if not (0 <= x <= w and 0 <= y <= h):
        raise LookupError("the vision model gave a position outside the screen")
    return round(x / scale), round(y / scale), str(data.get("label", target))


@tool(confirm="click on '{target}' on the screen", needs_confirm=lambda a: bool(config.SCREEN_CLICK_CONFIRM))
def click_on(target: str) -> ToolResult:
    """Click a button/link/icon you can describe, by looking at the screen (use only when no other tool fits)."""
    try:
        x, y, label = locate(str(target))
    except LookupError as e:
        return ToolResult(False, str(e))
    winapi.click(x, y)
    audit({"tool": "click_on", "target": target, "x": x, "y": y, "label": label})
    return ToolResult(True, f"clicked {label}", {"x": x, "y": y})
