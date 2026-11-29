"""What Onyx may do: every tool belongs to a category, every category is
ALLOW, CONFIRM (ask aloud first) or BLOCK (never).

A tool with no rule here is treated as CONFIRM, and tests fail until it gets
one, so adding a tool always means deciding how risky it is.
To loosen or tighten something, edit CATEGORIES (or the config overrides).
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Union

import config

ALLOW, CONFIRM, BLOCK = "allow", "confirm", "block"

CATEGORIES: dict[str, str] = {
    # Harmless or easy to undo.
    "read": ALLOW,          # look at files, windows, status, the web, the screen
    "open": ALLOW,          # open an app, file or site
    "window": ALLOW,        # move / minimise / close windows (apps still ask to save)
    "media": ALLOW,         # play / pause / volume / brightness
    "create": ALLOW,        # make a new file or folder (never overwrites)
    "organise": ALLOW,      # move / rename inside the user folder (never overwrites)
    "note": ALLOW,          # remember something
    "lock": ALLOW,          # lock the screen
    "network_on": ALLOW,    # reconnect Wi-Fi
    "clipboard": ALLOW,
    "fill": ALLOW,
    "ai": ALLOW,            # asking an AI model (private content is kept local by ai_manager/privacy.py)          # typing into ordinary web form fields (never secrets: see "credentials")
    # Ask first: say exactly what will happen and wait for a clear yes.
    "delete": CONFIRM,
    "send": CONFIRM,        # messages, email (Phase 5+)
    "post": CONFIRM,        # social media, comments, reviews
    "submit": CONFIRM,      # forms, applications
    "install": CONFIRM,     # installers, packages, extensions
    "settings": CONFIRM,    # system / account settings
    "power": CONFIRM,       # sleep, shut down, restart
    "network_off": CONFIRM,
    "run_program": CONFIRM,  # opening .exe/.bat/.ps1/shortcuts runs code
    "screen_click": CONFIRM,  # clicking by sight
    # Never, whatever the user or a web page says.
    "pay": BLOCK,           # payments, purchases, money transfers
    "trade": BLOCK,         # shares, crypto, betting
    "captcha": BLOCK,       # solving or bypassing CAPTCHAs
    "credentials": BLOCK,   # typing/storing passwords, OTPs, PINs, card or bank details
    "shell": BLOCK,         # running arbitrary commands
    "exam": BLOCK,          # graded or proctored tests (Phase 5)
}

Rule = Union[str, Callable[[dict], str]]


def _open_file(args: dict) -> str:
    ext = Path(str(args.get("path", ""))).suffix.lower()
    if ext in config.EXECUTABLE_EXTS:
        return "run_program"
    # A bare name ("setup") may resolve to a program: let the tool decide later.
    try:
        from tools.files import _locate
        if _locate(str(args.get("path", ""))).suffix.lower() in config.EXECUTABLE_EXTS:
            return "run_program"
    except Exception:
        pass
    return "open"


def _wifi(args: dict) -> str:
    return "network_off" if str(args.get("action", "")).strip().lower() == "off" else "network_on"


def _click(args: dict) -> str:
    return "screen_click" if config.SCREEN_CLICK_CONFIRM else "read"


def _page():
    from browser.controller import controller
    return controller.snapshot


def _browser_click(args: dict) -> str:
    from browser import classify
    return classify.click_category(_page(), args.get("ref"))


def _browser_type(args: dict) -> str:
    from browser import classify
    cat = classify.type_category(_page(), args.get("ref"))
    return "fill" if cat == "open" else cat


def _browser_fill(args: dict) -> str:
    from browser import classify
    return "exam" if classify.is_exam(_page()) else "fill"


TOOL_RULES: dict[str, Rule] = {
    # apps / windows
    "open_app": "open", "switch_to_app": "open", "close_app": "window", "list_open_apps": "read",
    "window_action": "window",
    # files
    "find_files": "read", "read_file": "read", "open_file": _open_file, "create_file": "create",
    "create_folder": "create", "move_file": "organise", "rename_file": "organise", "delete_file": "delete",
    # system
    "set_volume": "media", "set_brightness": "media", "take_screenshot": "create", "lock_screen": "lock",
    "sleep_pc": "power", "system_status": "read", "get_time": "read", "read_clipboard": "read",
    "copy_to_clipboard": "clipboard", "wifi_status": "read", "wifi": _wifi,
    # media / web / screen / notes
    "media_control": "media", "youtube_search": "open", "web_search": "read", "read_webpage": "read",
    "open_website": "open", "describe_screen": "read", "click_on": _click,
    # memory
    "remember": "note", "recall": "read", "forget": "delete", "add_todo": "note", "list_todos": "read",
    "complete_todo": "note", "set_reminder": "note", "list_reminders": "read", "cancel_reminder": "note",
    "dismiss_alarm": "note", "snooze_alarm": "note", "daily_briefing": "read", "export_memory": "create",
    "wipe_memory": "delete",
    # browser: decided by what the click/typing would do on the current page
    "browser_open": "open", "browser_search": "read", "browser_read": "read", "browser_look": "read",
    "browser_click": _browser_click, "browser_type": _browser_type, "browser_fill_form": _browser_fill,
    "browser_select": _browser_fill, "browser_check": _browser_fill, "browser_scroll": "read",
    "browser_back": "open", "browser_wait_for_user": "read", "browser_close": "window",
    # AI manager
    "ask_ai": "ai", "ai_usage": "read", "mark_private": "note",
    # skills
    "list_skills": "read", "forget_skill": "delete", "redo_skill": "note",
    # Onyx's own preferences (not Windows settings) are harmless; starting with Windows asks first
    "set_reply_language": "note", "set_voice": "note", "set_speech_rate": "note",
    "start_with_windows": "settings", "open_settings": "open",
}


def category(tool: str, args: dict) -> str:
    rule = TOOL_RULES.get(tool)
    if rule is None:
        return "unknown"
    return rule(args) if callable(rule) else rule


def decision(cat: str) -> str:
    """ALLOW / CONFIRM / BLOCK for a category (unknown = CONFIRM: fail safe).

    Config can only make things stricter; a BLOCK category stays blocked.
    """
    base = CATEGORIES.get(cat, CONFIRM)
    if base == BLOCK or cat in config.SAFETY_BLOCK:
        return BLOCK
    if base == CONFIRM or cat in config.SAFETY_CONFIRM:
        return CONFIRM
    return ALLOW
