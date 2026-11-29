# Onyx

A local, voice-controlled personal assistant for Windows. Say **"Onyx, open Notepad"** in English, Hindi or Marathi and it does it, answers aloud, and shows what it is doing with a glowing circle on your screen. It can control apps, windows, files, volume, brightness, media and Wi-Fi, search the web, and look at your screen.

Everything runs on your PC: speech recognition (faster-whisper), the brain and the screen-reading model (local models through Ollama), and your notes (SQLite). Only the voice (edge-tts) and web searches use the internet. If the voice is offline, Onyx shows its replies as text.

## Status

| Phase | Feature | State |
|---|---|---|
| 1 | Working voice loop, wake word, low latency, no echo, mic calibration, typed fallback | ✅ Done (needs your test on Windows) |
| 2 | Full PC control (tools/) | ✅ Done (needs your test on Windows) |
| 3 | Safety layer | Next (spoken yes/no for risky tools is already in) |
| 4 | Memory and reminders | Planned |
| 5 | Browser agent | Planned |
| 6 | AI manager (Claude / Gemini / ChatGPT) | Planned |
| 7 | Skills (self-improvement) | Planned |
| 8 | Language and voice quality | Planned |
| 9 | Polish, tray, installer | Planned |

## Setup (Windows 10/11)

1. Install **Python 3.10+** from python.org (tick *Add python.exe to PATH*).
2. Install **Ollama** from ollama.com, then pull the models once:
   ```powershell
   ollama pull qwen2.5:3b      # the brain
   ollama pull qwen2.5vl:3b    # optional: lets Onyx look at the screen
   ```
3. In this folder:
   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. Check everything:
   ```powershell
   python main.py --check
   ```
   It reports Ollama, the microphone, the Whisper device (CPU or GPU) and the online voice.
5. Start Onyx:
   ```powershell
   python main.py
   ```
   The first start downloads the Whisper model (`small`, about 480 MB), which takes a minute.

## Using it

- Say **"Onyx"** and then your command, in one breath or with a pause:
  - "Onyx, open Notepad"
  - "ओनिक्स, नोटपैड खोलो" / "Onyx, notepad ओपन करो"
  - "ओनिक्स, नोटपॅड उघड"
  - "Onyx, remember that my meeting is at 10"
  - "Onyx" … (circle starts listening) … "open calculator"
- **Things to say** (each works in English, Hindi, Marathi and Hinglish):

  | Area | Examples |
  |---|---|
  | Apps | "open Notepad", "क्रोम बंद करो", "क्रोमवर जा", "switch to Spotify", "which apps are open?" |
  | Windows | "minimize this window", "maximize Chrome", "snap Chrome to the left", "show the desktop", "विंडो छोटी करो" |
  | Files | "find my resume", "open my resume", "read my notes file", "create a file called shopping with eggs", "move notes.txt to the desktop", "rename it to groceries", "delete the old resume" (asks first) |
  | System | "volume 40", "आवाज़ बढ़ाओ", "आवाज कमी कर", "mute", "brightness up", "take a screenshot", "lock the screen", "बैटरी कितनी है", "किती वाजले", "is Wi-Fi connected?", "turn Wi-Fi off" (asks first), "put the PC to sleep" (asks first), "copy this to the clipboard" |
  | Media | "pause the music", "next song", "अगला गाना", "पुढचं गाणं", "play Arijit Singh on YouTube", "youtube pe bhajan chalao" |
  | Screen | "what's on my screen?", "what does this error say?", "click the Save button" (asks first) |
  | Web | "search the web for Pune weather", "open wikipedia.org", "summarise this page …" |

- **Risky actions ask first.** These always ask aloud first: deleting, sleep, turning Wi-Fi off, running a program (.exe, .bat, .ps1, shortcuts…) and clicking by sight. Answer "yes / haan / हाँ / होय / हो" or "no / nahi / नको". Silence, an unclear answer, or anything mixed counts as **no**.
- **Type** commands in the terminal at any time. The wake word is optional when typing. Also `pause`, `resume`, `quit`.
- **The circle** (bottom-right): drag it anywhere. Right-click for *Pause/Resume* and *Quit Onyx*.
  - idle: slow breathing
  - listening: grows and glows with your voice
  - thinking: a spinning ring
  - speaking: ripples
  - paused: grey
- Flags: `--text` (no microphone), `--no-orb`, `--check`, `-v` (show log lines in the console).
- Logs: `data/logs/onyx.log`. Notes: `data/onyx.db`.

## How Phase 1 works

**Wake word.** By default every utterance is transcribed, and Onyx only reacts if the **first word** (after an optional "hey", "ok" or "अरे") is a spelling of Onyx: `Onyx`, `Onix`, `ओनिक्स`, `ऑनिक्स`, `ओनेक्स`, and Whisper's split forms such as "On X". Matching is fuzzy and works across scripts, but short words must match exactly, so "one", "only", "onions", "phonics", "my onyx ring" and "open notepad" (without the wake word) do not trigger it. Spellings live in `WAKE_WORDS` in `config.py`.

For a lower-CPU, audio-level wake word, train an "Onyx" model with openWakeWord's training notebook, save it as `models/onyx.onnx`, and run `pip install -r requirements-wakeword.txt`. Onyx then uses it automatically and transcribes nothing until it hears "Onyx". If the model is missing or fails to load, Onyx falls back to the text match.

**Speed.**
- The Whisper model loads once at start-up, with a warm-up pass.
- Ollama is told to keep the model in memory (`keep_alive`) and is warmed up at start-up.
- Replies are streamed, and the first sentence is spoken while the model is still writing the rest.
- While one sentence plays, the next is being synthesized.
- Simple "open X" commands in all three languages skip the model entirely.

**No echo.** While Onyx speaks, and for 0.35 s after, microphone audio is dropped at the source, so Onyx never hears itself.

**Mic calibration.** For the first 1.5 s Onyx measures the room and sets the speech threshold at 3× the noise level. Talking during that time doesn't spoil it. Afterwards the threshold slowly follows the room, for example when a fan turns on. If the mic stops delivering audio (unplugged), Onyx reopens it.

**Fallbacks.**
- No microphone: Onyx says so and takes typed commands.
- Ollama not running: Onyx says so, and "open X" commands still work.
- No internet for the voice: replies are printed.
- A GPU without CUDA libraries: Onyx falls back to the CPU.

**Language.** Whisper is limited to English, Hindi and Marathi, so Hindi heard as Urdu is re-transcribed as Hindi. The reply language comes from the model, or from the verb for quick commands: "उघड" means Marathi even if Whisper guessed Hindi.

## How Phase 2 works

**Tools.** Every action is a small function in `tools/` with the `@tool` decorator. It's registered automatically and described to the model by its docstring. To add one, write a function in the right module (or a new module), and Onyx can use it. `tools/winapi.py` is the only file that calls Windows directly, through `ctypes` (no pywin32).

**Fast path.** Everyday commands, like apps, volume, brightness, media, YouTube, screenshot, lock, time, battery and window moves, are recognised instantly in all three languages without asking the model. Everything else goes to the brain.

**Brain steps.** The model picks a tool. Tools that return information (files found, battery, a web page, what's on screen) and tools that fail send their result back to the model. It then answers in your language or takes another step, such as "find my resume" followed by "open it". There are at most 3 steps per command.

**Files safety.**
- Onyx reads anywhere you can read.
- It creates, moves, renames and deletes only inside your user folder (`WRITE_ROOTS`).
- It never overwrites a file.
- Delete always goes to the Recycle Bin.
- Desktop, Documents, Downloads and the other folders are found where Windows really keeps them, including when OneDrive has moved them.

**Apps.** Onyx opens the apps in `APPS` in `config.py`, and also anything in your Start Menu (turn that off with `ALLOW_START_MENU_APPS = False`). Closing an app is a normal close, so the app still asks you to save unsaved work.

**Wi-Fi.** "Off" disconnects from the current network (turning the radio off needs admin rights). "On" reconnects to the network you were on, or opens Wi-Fi settings.

**Screen.** "What's on my screen" and "click the …" take a screenshot, shrink it to 1280 px, and ask a local vision model (`VISION_MODEL`, default `qwen2.5vl:3b`). Clicking always asks first (`SCREEN_CLICK_CONFIRM`). Every look and click is written to `data/logs/computer_use.jsonl`. A small vision model can miss small buttons, so use direct tools when they exist.

**Web.** Searches use DuckDuckGo's plain HTML page, so no account or API key is needed. Page reading keeps the article text and drops menus, scripts and footers. Onyx never reads URLs aloud.

## Settings

Everything is in `config.py`: Ollama model and URL, Whisper size and device, wake words and strictness, mic thresholds, voices and speaking rate, the app allowlist, and the orb size, colour and position. Any setting can be overridden without editing the file, using an `ONYX_<NAME>` environment variable or a line in `.env` (copy `.env.example`).

- Better Hindi/Marathi recognition: `ONYX_WHISPER_MODEL=medium` (needs a GPU to be fast).
- A smarter brain: `ONYX_OLLAMA_MODEL=qwen2.5:7b` (needs about 8 GB of RAM).
- Add an app: add an entry to `APPS` with its exe (or URI) and spoken names. Most installed apps work already through the Start Menu.
- Phase 2 settings: `WRITE_ROOTS`, `EXECUTABLE_EXTS`, `SCREENSHOT_DIR`, `VOLUME_STEP`, `BRIGHTNESS_STEP`, `VISION_MODEL`, `SCREEN_CLICK_CONFIRM`, `MAX_TOOL_STEPS`, `CONFIRM_TIMEOUT`.

## Tests

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

The tests cover:
- the wake word (17 ways of saying Onyx, 15 kinds of random speech)
- quick commands in three languages
- tools and the allowlist
- mic calibration and speech detection
- reply streaming at every chunk size
- Ollama errors
- the speaker (text fallback, echo tail, stopping)
- the whole loop end to end, from mic frames to the tool call, the spoken reply and each circle state, for English, Hindi and Marathi

Only Whisper, the sound card, edge-tts and Ollama are replaced by fakes.

Phase 2 adds:
- tests for every tool area
- confirmation tests: risky tools can't run without a clear yes, by voice or typed, and silence means no
- `tests/test_commands.py`: 27 spoken commands run through the whole assistant
- `tests/test_windows_real.py`: real Win32 calls (opening, snapping, focusing and closing Notepad, the clipboard, screenshots, the Recycle Bin)

GitHub Actions (`.github/workflows/onyx.yml`) runs everything on Windows with Python 3.10 and on Linux with every push that touches `onyx/`.

Some commands go to the model rather than the fast path. For those, the tests check what happens after the model picks a tool. Whether your local model picks the right tool is what the hands-on test below checks.

### Phase 1 acceptance test (on your PC)

1. `python main.py --check`: every line should be `[ok]`.
2. `python main.py`, then wait for "Onyx is listening".
3. Say **"Onyx, open Notepad"**. The circle should go listening → thinking → speaking → idle, Notepad should open, and Onyx should say "Opening Notepad."
4. Say **"ओनिक्स, नोटपैड खोलो"**. Notepad should open and the reply should be in Hindi.
5. Say **"ओनिक्स, नोटपॅड उघड"**. Notepad should open and the reply should be in Marathi.
6. Talk normally without saying Onyx. Nothing should happen.
7. Say "Onyx, tell me a joke". While Onyx is speaking, its own voice must not trigger anything.
8. Start with the mic unplugged: Onyx says it can't find a microphone, and typing `open notepad` works.

### Phase 2 acceptance test (on your PC)

Say these with "Onyx, …" first. Mix languages freely.
1. "open Notepad"
2. "snap Notepad to the left"
3. "switch to Chrome"
4. "minimize this window"
5. "close Notepad"
6. "volume 30"
7. "आवाज़ बढ़ाओ"
8. "brightness down"
9. "take a screenshot"
10. "बैटरी कितनी है"
11. "किती वाजले"
12. "is Wi-Fi connected?"
13. "find my resume"
14. "open my resume"
15. "create a file called test with hello inside"
16. "delete test.txt", then say "nahi": nothing is deleted
17. "play Arijit Singh on YouTube"
18. "next song"
19. "search the web for Pune weather"
20. "what's on my screen?" (needs `qwen2.5vl:3b`)

If something fails, run `python main.py -v` and send me the lines from `data/logs/onyx.log`. They show what Whisper heard (`heard [hi 0.93, 0.8s]: ...`), the calibrated threshold, and each tool call.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Ollama is not running" | Start the Ollama app, or run `ollama serve`. |
| "model … is not installed" | `ollama pull qwen2.5:3b` |
| Onyx never wakes | In the log, check `heard [...]` lines. If nothing is heard, the mic threshold is too high: lower `NOISE_MULTIPLIER` or pick `MIC_DEVICE`. If Whisper mishears "Onyx", add that spelling to `WAKE_WORDS`. |
| Wakes on random speech | Raise `WAKE_FUZZY` (e.g. 0.88) or train an openWakeWord model. |
| Hindi/Marathi words are wrong | Use `ONYX_WHISPER_MODEL=medium`. |
| Slow replies on CPU | Use `ONYX_WHISPER_MODEL=base` and a smaller Ollama model (`qwen2.5:1.5b`). |
| "Brightness can't be controlled" | External monitors need DDC/CI turned on in the monitor's menu. Laptop screens work out of the box. |
| "vision model not installed" | `ollama pull qwen2.5vl:3b`, or set `ONYX_VISION_MODEL` to another vision model, e.g. `llava`. |
| Onyx picks the wrong tool | Try a bigger brain: `ONYX_OLLAMA_MODEL=qwen2.5:7b`. Everyday commands use the fast path and don't depend on the model. |
| Volume changes in steps, not exact | `pip install pycaw` (it's in `requirements.txt`). Without it, Onyx falls back to the volume keys. |
| Devanagari shows as `???` in the terminal | Use Windows Terminal. Onyx switches the console to UTF-8 itself. |

## Layout

```
main.py         start-up, flags, logging; orb on the main thread
assistant.py    the loop: voice thread + command worker + multi-step tools + yes/no questions
brain.py        Ollama client, streaming JSON reply parser
intents.py      instant everyday commands in English/Hindi/Marathi/Hinglish
answers.py      understanding a spoken yes/no (unclear = no)
phrases.py      spoken messages and confirmation questions in three languages
orb.py          the glowing circle (tkinter)
state.py        shared state (mode, level, paused, speaking)
textinput.py    typed commands
config.py       every setting
tools/
  registry.py   @tool decorator, run_tool (confirmation gate), descriptions for the model
  winapi.py     the only file that calls Win32 (ctypes)
  paths.py      user folders, where Onyx may write
  apps.py       open / close / switch apps, Start Menu discovery
  files.py      find / open / read / create / move / rename / delete (Recycle Bin)
  system.py     volume, brightness, screenshot, lock, sleep, status, time, clipboard, Wi-Fi
  windows.py    minimize / maximize / restore / close / snap / focus
  media.py      media keys, YouTube search
  screen.py     describe the screen, click by sight (logged)
  web.py        web search, read a page, open a site
  notes.py      remember (Phase 4 replaces this with full memory)
voice/
  mic.py        microphone stream with echo gate
  vad.py        speech detection and auto-calibration
  stt.py        faster-whisper, GPU/CPU auto, language limits
  wake.py       wake word (text match / openWakeWord)
  tts.py        edge-tts voices, streaming playback
  text.py       Devanagari/Latin normalisation for matching
tests/          pytest suite
```
