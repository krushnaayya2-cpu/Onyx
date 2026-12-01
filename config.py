"""All Onyx settings live here. Secrets go in .env, never in this file.

Paths are relative to this folder, so nothing is tied to one machine.
Any value can be overridden with an environment variable of the same name
prefixed with ONYX_ (e.g. ONYX_WHISPER_MODEL=medium).
"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _load_dotenv(path: Path) -> None:
    """Tiny .env reader (KEY=VALUE lines) so we don't need python-dotenv."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


def _env(name: str, default):
    """Read ONYX_<name> from the environment, cast to the default's type."""
    raw = os.environ.get("ONYX_" + name)
    if raw is None:
        return default
    if isinstance(default, bool):
        return raw.strip().lower() in ("1", "true", "yes", "on")
    if isinstance(default, int):
        return int(raw)
    if isinstance(default, float):
        return float(raw)
    return raw


# --- Paths -----------------------------------------------------------------
DATA_DIR = Path(_env("DATA_DIR", str(BASE_DIR / "data")))
DB_PATH = DATA_DIR / "onyx.db"
LOG_DIR = DATA_DIR / "logs"
MODELS_DIR = BASE_DIR / "models"

# --- Brain (local model through Ollama) -------------------------------------
OLLAMA_URL = _env("OLLAMA_URL", "http://localhost:11434")
# qwen2.5 handles Hindi/Marathi and strict JSON well for its size.
# Bigger and better if your PC can take it: "qwen2.5:7b".
OLLAMA_MODEL = _env("OLLAMA_MODEL", "qwen2.5:3b")
OLLAMA_KEEP_ALIVE = _env("OLLAMA_KEEP_ALIVE", "30m")  # keep the model in RAM between commands
OLLAMA_TIMEOUT = _env("OLLAMA_TIMEOUT", 60.0)
OLLAMA_TEMPERATURE = 0.3
# Context window for the brain. Must hold the instructions (~3k tokens) plus the
# conversation; Ollama's own default can be smaller and silently cut the start off.
OLLAMA_NUM_CTX = _env("OLLAMA_NUM_CTX", "auto")  # auto = 8192
HISTORY_TURNS = 6  # past user/assistant pairs sent with each request

# Answer "open notepad" style commands instantly without calling the model.
QUICK_INTENTS = _env("QUICK_INTENTS", True)

# --- Speech to text (faster-whisper) -----------------------------------------
# tiny/base are fast but weak at Hindi/Marathi; small is a good CPU default;
# medium/large-v3 are much better at Hindi/Marathi if you have a GPU.
WHISPER_MODEL = _env("WHISPER_MODEL", "auto")  # auto = large-v3-turbo on a GPU, small on CPU
WHISPER_DEVICE = _env("WHISPER_DEVICE", "auto")  # auto | cpu | cuda
WHISPER_COMPUTE = _env("WHISPER_COMPUTE", "auto")  # auto | int8 | float16 | ...
WHISPER_BEAM = 1  # 1 = greedy (fastest). 5 is slightly more accurate.
WHISPER_THREADS = "auto"  # CPU threads for Whisper (auto = physical cores, up to 8)
# On CPU, every bit of speech in the room is first checked for "Onyx" with this small
# model; the full model only runs when it hears the wake word. "" = no check (GPU).
WAKE_GATE_MODEL = _env("WAKE_GATE_MODEL", "auto")  # auto = "tiny" on CPU, off on a GPU
LANGUAGES = ("en", "hi", "mr")  # anything else is re-transcribed as the closest of these
# Names Whisper should expect; improves spelling of the wake word and apps.
WHISPER_HINT = "Onyx, ओनिक्स. Notepad, Chrome, Calculator, नोटपैड, नोटपॅड."
WHISPER_EXTRA_WORDS: list[str] = []  # names Whisper should spell right: people, places, your apps
WHISPER_RECHECK_MARATHI = True  # re-transcribe as Marathi when "Hindi" text is really Marathi

# --- Wake word ---------------------------------------------------------------
# "auto": use openWakeWord if OWW_MODEL exists, otherwise Whisper text match.
# "openwakeword" or "text" to force one.
WAKE_ENGINE = _env("WAKE_ENGINE", "auto")
OWW_MODEL = MODELS_DIR / _env("OWW_MODEL", "onyx.onnx")
OWW_THRESHOLD = _env("OWW_THRESHOLD", 0.5)
# Spellings Whisper produces for "Onyx" (Latin and Devanagari are both fine).
WAKE_WORDS = [
    "onyx", "onix", "oniks", "onyks", "onex", "oneks", "onics", "onnix", "onx",
    "ओनिक्स", "ओनिक्‍स", "ऑनिक्स", "ओनेक्स", "ओनिकस", "ओनिक्श",
] + [w.strip().lower() for w in _env("EXTRA_WAKE_WORDS", "").split(",") if w.strip()]  # added by --doctor
WAKE_PREFIXES = ["hey", "hi", "ok", "okay", "o", "arre", "are", "ae", "ए", "अरे", "ओ", "हे"]
WAKE_FUZZY = 0.8  # 0..1 similarity needed after normalising; higher = stricter
SAY_READY = _env("SAY_READY", True)  # say "Onyx is ready" once it's listening
COMMAND_TIMEOUT = 6.0  # seconds to wait for a command after a bare "Onyx"

# --- Microphone --------------------------------------------------------------
_mic = _env("MIC_DEVICE", "")
MIC_DEVICE = (int(_mic) if _mic.strip().isdigit() else _mic.strip()) or None  # None = Windows default input
SAMPLE_RATE = 16000
FRAME_MS = 30
CALIBRATE_SECONDS = 1.5  # measured at startup to set the noise threshold
NOISE_MULTIPLIER = 3.0  # speech must be this many times louder than the room
MIN_THRESHOLD = 0.004  # RMS clamps for the auto threshold
MAX_THRESHOLD = 0.08
NOISE_ADAPT = 0.01  # how fast the noise floor follows the room while idle
SILENCE_SECONDS = 0.7  # this much quiet ends an utterance
MIN_SPEECH_SECONDS = 0.25
MAX_UTTERANCE_SECONDS = 12.0
PRE_ROLL_SECONDS = 0.3  # audio kept from before speech started
ECHO_TAIL_SECONDS = 0.35  # mic stays deaf this long after Onyx stops talking
# Interrupting Onyx while it speaks: say "Onyx stop" ("ओनिक्स रुको", "ओनिक्स थांब").
BARGE_IN = _env("BARGE_IN", True)
BARGE_IN_NEED_WAKE = True  # the wake word must come first, so Onyx's own voice can't stop it
BARGE_IN_LOUDER = 2.0  # while it speaks, you must be this many times louder than the room noise

# --- Text to speech ----------------------------------------------------------
VOICES = {
    "en": "en-IN-NeerjaNeural",
    "hi": "hi-IN-SwaraNeural",
    "mr": "mr-IN-AarohiNeural",
}
DEFAULT_LANG = "en"
TTS_RATE = "+5%"
TTS_TIMEOUT = 15.0
# Offline voices (no internet): Piper voices in models/piper (see README), then Windows' own.
PIPER_DIR = MODELS_DIR / "piper"
PIPER_VOICES = {"en": "en_US-lessac-medium", "hi": "hi_IN-rohan-medium",
                "mr": "hi_IN-rohan-medium"}  # a Marathi Piper voice can be set here; Hindi reads Devanagari well
OFFLINE_RETRY_SECONDS = 60.0  # how often to try the online voice again
SPEAK_MAX_CHARS = 400  # longer replies are cut short aloud ("the rest is on screen")

# --- Apps Onyx may open (allowlist) ------------------------------------------
# target is passed to the Windows shell (os.startfile): an exe on PATH /
# App Paths, or a URI such as ms-settings:. Add your own here.
APPS = {
    "notepad": {"target": "notepad.exe", "aliases": ["notepad", "note pad", "नोटपैड", "नोटपॅड", "नोटपेड", "नोट पैड"]},
    "calculator": {"target": "calc.exe", "aliases": ["calculator", "calc", "कैलकुलेटर", "कॅल्क्युलेटर", "कॅलक्युलेटर"]},
    "paint": {"target": "mspaint.exe", "aliases": ["paint", "ms paint", "पेंट"]},
    "chrome": {"target": "chrome.exe", "aliases": ["chrome", "google chrome", "क्रोम", "गूगल क्रोम"]},
    "edge": {"target": "msedge.exe", "aliases": ["edge", "microsoft edge", "एज"]},
    "explorer": {"target": "explorer.exe", "aliases": ["file explorer", "explorer", "files", "फाइल", "फाइल्स"]},
    "settings": {"target": "ms-settings:", "aliases": ["settings", "सेटिंग", "सेटिंग्स", "सेटिंग्ज"]},
    "terminal": {"target": "wt.exe", "aliases": ["terminal", "windows terminal", "टर्मिनल"]},
}

# --- PC control (Phase 2) -----------------------------------------------------
# Apps found in the Start Menu may be opened too (things you installed yourself).
ALLOW_START_MENU_APPS = _env("ALLOW_START_MENU_APPS", True)
# Files: Onyx may create/move/rename/delete only inside these folders.
# Reading is allowed anywhere you can read. Empty = your user folder.
WRITE_ROOTS: list[str] = []
FILE_SEARCH_MAX_ENTRIES = 80_000  # stop a search after this many files...
FILE_SEARCH_SECONDS = 4.0  # ...or this long
FILE_SKIP_DIRS = {"appdata", "node_modules", ".git", "__pycache__", "$recycle.bin", ".venv", "venv",
                  "site-packages", "windows", "program files", "program files (x86)", "programdata"}
READ_MAX_CHARS = 3000  # how much of a file / web page the model gets to see
# Opening these runs code, so it needs a spoken "yes" first.
EXECUTABLE_EXTS = {".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
                   ".wsh", ".scr", ".com", ".pif", ".reg", ".hta", ".cpl", ".jar", ".lnk", ".url"}
SCREENSHOT_DIR = _env("SCREENSHOT_DIR", "")  # empty = Pictures\Screenshots
VOLUME_STEP = 10  # percent per "volume up"
BRIGHTNESS_STEP = 20
# Screen understanding: a vision model in Ollama ("ollama pull qwen2.5vl:3b").
VISION_MODEL = _env("VISION_MODEL", "qwen2.5vl:3b")
VISION_MAX_SIDE = 1280  # screenshots are scaled down to this before the model sees them
VISION_KEEP_ALIVE = "2m"  # the vision model is big: free its memory soon after use
SCREEN_CLICK_CONFIRM = _env("SCREEN_CLICK_CONFIRM", True)  # ask before clicking by sight
# Web (no login, no API key).
WEB_SEARCH_URL = "https://html.duckduckgo.com/html/"
YOUTUBE_SEARCH_URL = "https://www.youtube.com/results?search_query={q}"
WEB_TIMEOUT = 10.0
WEB_RESULTS = 5
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Onyx/0.2"
# A command may take several tool steps (find a file, then open it).
MAX_TOOL_STEPS = 3
CONFIRM_TIMEOUT = 8.0  # seconds to wait for a spoken yes/no

# --- Safety (Phase 3) -------------------------------------------------------------
# The rules themselves are in safety/rules.py. These only make things STRICTER:
# add a category name to ask first ("organise") or to never allow it ("open").
SAFETY_CONFIRM: set[str] = set()
SAFETY_BLOCK: set[str] = set()
KILL_HOTKEY = _env("KILL_HOTKEY", "ctrl+alt+esc")  # "" to turn the hotkey off
# Words that stop everything (after "Onyx", or on their own while Onyx is busy).
STOP_WORDS = ["stop", "stop it", "cancel", "abort", "enough", "bas", "ruko", "ruk jao", "rukk", "thamb", "thamba",
              "बस", "रुको", "रुक जाओ", "रुकिए", "थांब", "थांबा", "थांबव", "स्टॉप", "बंद करो", "बंद कर"]
AUDIT_ARG_CHARS = 300  # long arguments are cut in the audit log

# --- Memory and reminders (Phase 4) -----------------------------------------------
# Embedding model for "search by meaning" ("ollama pull paraphrase-multilingual").
# Multilingual (Hindi/Marathi/English). Better but bigger: "bge-m3". "" = keyword search only.
EMBED_MODEL = _env("EMBED_MODEL", "paraphrase-multilingual")
EMBED_TIMEOUT = 5.0
MEMORY_TOP_K = 4  # memories put into the brain's prompt (only if relevant enough)
MEMORY_MIN_SCORE = 0.45  # 0..1 relevance needed
TASK_MEMORY = True  # remember what Onyx did ("opened resume.pdf") for "what did I do yesterday?"
SUMMARY_EVERY = 8  # conversation turns between summary updates
SUMMARY_MAX_CHARS = 600
SUMMARY_IDLE_SECONDS = 45.0  # write the summary only after this much quiet (keeps replies fast)
REMINDER_MISSED_HOURS = 12  # reminders missed while the PC was off are announced if newer than this
ALARM_REPEATS = 3  # an alarm rings this many times unless you say stop / "I'm up"
ALARM_REPEAT_SECONDS = 60
SNOOZE_MINUTES = 5
BRIEFING_TODOS = 5
CHIME = True  # a short tone before reminders and alarms

# --- Browser agent (Phase 5) ------------------------------------------------------
# Chrome refuses automation of your everyday profile (since Chrome 136), so Onyx uses
# its own Chrome profile: sign in to your sites there once and it stays signed in.
BROWSER_PROFILE_DIR = _env("BROWSER_PROFILE_DIR", str(DATA_DIR / "browser-profile"))
BROWSER_CHANNEL = _env("BROWSER_CHANNEL", "chrome")  # chrome | msedge | "" (Playwright's Chromium)
BROWSER_EXECUTABLE = _env("BROWSER_EXECUTABLE", "")  # a specific browser exe (overrides the channel)
BROWSER_HEADLESS = _env("BROWSER_HEADLESS", False)
BROWSER_SEARCH_URL = _env("BROWSER_SEARCH_URL", "https://www.google.com/search?q={q}")
BROWSER_TIMEOUT_MS = 15000
BROWSER_MAX_STEPS = 12  # tool steps allowed for one web task
BROWSER_NARRATE = True  # say a few words ("Opening irctc.co.in") as it works
USER_ACTION_TIMEOUT = 180.0  # seconds to wait while you type a password / solve a CAPTCHA

# --- AI manager (Phase 6) ----------------------------------------------------------
# Cloud models are reached only through their official APIs, with keys from .env:
# ANTHROPIC_API_KEY, OPENAI_API_KEY, GEMINI_API_KEY. A provider without a key is skipped.
# IDs and prices (US$ per 1M tokens, in/out) are editable; check them against each
# provider's pricing page now and then (Gemini Flash's introductory price ends 1 Jan 2027).
AI_MODELS: dict[str, dict] = {
    "local": {"provider": "ollama", "model": OLLAMA_MODEL, "context_chars": 60_000, "price": (0.0, 0.0)},
    "local-vision": {"provider": "ollama", "model": VISION_MODEL, "context_chars": 20_000, "price": (0.0, 0.0),
                     "vision": True},
    "claude": {"provider": "anthropic", "model": "claude-opus-5-5", "context_chars": 3_000_000,
               "price": (4.0, 20.0), "vision": True, "pdf": True},
    "gpt": {"provider": "openai", "model": "gpt-5.5", "context_chars": 1_000_000, "price": (5.0, 30.0),
            "vision": True, "pdf": True},
    "gemini-pro": {"provider": "gemini", "model": "gemini-3.1-pro-preview", "context_chars": 3_000_000,
                   "price": (4.0, 18.0), "vision": True, "pdf": True},
    "gemini-flash": {"provider": "gemini", "model": "gemini-3.7-flash", "context_chars": 3_000_000,
                     "price": (1.5, 7.5), "vision": True, "pdf": True},
}
# Which model handles which kind of task, in order of preference (later = fallback).
AI_ROUTES: dict[str, list[str]] = {
    "private": ["local", "local-vision"],        # never leaves the PC
    "simple": ["local", "gemini-flash"],         # quick facts, small talk: fast and free
    "code": ["claude", "gpt", "gemini-pro", "local"],
    "reasoning": ["gpt", "claude", "gemini-pro", "local"],
    "writing": ["claude", "gpt", "gemini-flash", "local"],
    "long": ["gemini-pro", "claude", "gpt", "local"],  # long documents: long-context models
    "vision": ["gemini-flash", "gpt", "claude", "local-vision"],
}
AI_MONTHLY_BUDGET_USD = _env("AI_MONTHLY_BUDGET_USD", 5.0)  # cloud spending stops at this per month
AI_BUDGET_WARN = 0.8  # say so once when this share of the budget is used
AI_MAX_OUTPUT_TOKENS = 16000
AI_TIMEOUT = 180.0
AI_LONG_CHARS = 40_000  # more text than this (prompt + files) counts as a "long document" task
AI_SHARE_MEMORY = _env("AI_SHARE_MEMORY", False)  # send relevant personal memories to cloud models?
PRIVATE_PATHS: list[str] = []  # folders whose files never go to a cloud model (besides "private" names)
AI_ANSWERS_DIR = _env("AI_ANSWERS_DIR", "")  # empty = Documents\Onyx answers
AI_BASE_URLS: dict[str, str] = {}  # provider -> base URL override (tests, proxies)

# --- Skills (Phase 7) ---------------------------------------------------------------
# Tasks that took several steps are saved in data/skills/*.json and replayed next time.
SKILLS = _env("SKILLS", True)

# --- Desktop (Phase 9) ---------------------------------------------------------------
DASHBOARD = _env("DASHBOARD", True)  # live activity, errors and controls at http://127.0.0.1:8765/
DASHBOARD_PORT = _env("DASHBOARD_PORT", 8765)
TRAY = _env("TRAY", True)  # system tray icon (Windows)

# --- Orb ---------------------------------------------------------------------
ORB_SIZE = 140  # window size in px (the circle itself is smaller)
ORB_COLOR = (0, 229, 255)  # cyan
ORB_MARGIN = (40, 80)  # px from the right / bottom edge of the screen
ORB_FPS = "auto"  # frames per second while listening/thinking/speaking (auto: 30, or 20 on a small PC)
ORB_FPS_IDLE = "auto"  # while just breathing (auto: 12, or 8); slower = less CPU and battery
POWER_SAVER = _env("POWER_SAVER", True)  # unplugged and low battery: animate less
POWER_SAVER_PERCENT = 30

# --- Input -------------------------------------------------------------------
TEXT_INPUT = _env("TEXT_INPUT", True)  # also accept typed commands in the terminal
