"""Media keys (work with Spotify, YouTube in the browser, VLC, ...) and YouTube searches."""
from __future__ import annotations

import urllib.parse

import config
from tools import winapi
from tools.registry import ToolResult, tool

_KEYS = {
    "play": "play_pause", "pause": "play_pause", "play_pause": "play_pause", "toggle": "play_pause",
    "resume": "play_pause", "stop": "stop",
    "next": "next", "skip": "next", "next_track": "next",
    "previous": "previous", "prev": "previous", "back": "previous", "previous_track": "previous",
}


@tool
def media_control(action: str) -> ToolResult:
    """Control whatever is playing: play, pause, next, previous or stop."""
    a = str(action).strip().lower().replace(" ", "_")
    key = _KEYS.get(a)
    if key is None:
        return ToolResult(False, f"unknown media action '{action}'")
    winapi.press(key)
    return ToolResult(True, f"media {a}")


def _open_url(url: str) -> None:
    import tools.apps
    tools.apps.launcher(url)  # the default browser opens it


@tool
def youtube_search(query: str) -> ToolResult:
    """Open YouTube search results for something (songs, videos, channels)."""
    q = str(query).strip()
    if not q:
        return ToolResult(False, "nothing to search for")
    _open_url(config.YOUTUBE_SEARCH_URL.format(q=urllib.parse.quote_plus(q)))
    return ToolResult(True, f"opened YouTube results for {q}")
