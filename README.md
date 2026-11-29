# Onyx

A local, voice-controlled personal assistant for Windows. Say **"Onyx, open Notepad"** in English, Hindi or Marathi and it does it, answers aloud, and shows what it is doing with a glowing circle on your screen.

Everything runs on your PC: speech recognition (faster-whisper), the brain (a local model through Ollama) and your notes (SQLite). Only the voice (edge-tts) uses the internet, and if it is offline, Onyx shows its replies as text.

## Status

| Phase | Feature | State |
|---|---|---|
| 1 | Working voice loop, wake word, low latency, no echo, mic calibration, typed fallback | ✅ Done (needs your test on Windows) |
| 2 | Full PC control (tools/) | Next |
| 3 | Safety layer | Planned |
| 4 | Memory and reminders | Planned |
| 5 | Browser agent | Planned |
| 6 | AI manager (Claude / Gemini / ChatGPT) | Planned |
| 7 | Skills (self-improvement) | Planned |
| 8 | Language and voice quality | Planned |
| 9 | Polish, tray, installer | Planned |

## Setup (Windows 10/11)

1. Install **Python 3.10+** from python.org (tick *Add python.exe to PATH*).
2. Install **Ollama** from ollama.com, then pull the model once:
   ```powershell
   ollama pull qwen2.5:3b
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

## Settings

Everything is in `config.py`: Ollama model and URL, Whisper size and device, wake words and strictness, mic thresholds, voices and speaking rate, the app allowlist, and the orb size, colour and position. Any setting can be overridden without editing the file, using an `ONYX_<NAME>` environment variable or a line in `.env` (copy `.env.example`).

- Better Hindi/Marathi recognition: `ONYX_WHISPER_MODEL=medium` (needs a GPU to be fast).
- A smarter brain: `ONYX_OLLAMA_MODEL=qwen2.5:7b` (needs about 8 GB of RAM).
- Add an app: add an entry to `APPS` with its exe (or URI) and spoken names.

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

### Phase 1 acceptance test (on your PC)

1. `python main.py --check`: every line should be `[ok]`.
2. `python main.py`, then wait for "Onyx is listening".
3. Say **"Onyx, open Notepad"**. The circle should go listening → thinking → speaking → idle, Notepad should open, and Onyx should say "Opening Notepad."
4. Say **"ओनिक्स, नोटपैड खोलो"**. Notepad should open and the reply should be in Hindi.
5. Say **"ओनिक्स, नोटपॅड उघड"**. Notepad should open and the reply should be in Marathi.
6. Talk normally without saying Onyx. Nothing should happen.
7. Say "Onyx, tell me a joke". While Onyx is speaking, its own voice must not trigger anything.
8. Start with the mic unplugged: Onyx says it can't find a microphone, and typing `open notepad` works.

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
| Devanagari shows as `???` in the terminal | Use Windows Terminal. Onyx switches the console to UTF-8 itself. |

## Layout

```
main.py         start-up, flags, logging; orb on the main thread
assistant.py    the loop: voice thread + command worker
brain.py        Ollama client, streaming JSON reply parser
intents.py      instant "open X" in English/Hindi/Marathi
tools.py        @tool registry: open_app (allowlist), remember (SQLite)
phrases.py      spoken error/status messages in three languages
orb.py          the glowing circle (tkinter)
state.py        shared state (mode, level, paused, speaking)
textinput.py    typed commands
config.py       every setting
voice/
  mic.py        microphone stream with echo gate
  vad.py        speech detection and auto-calibration
  stt.py        faster-whisper, GPU/CPU auto, language limits
  wake.py       wake word (text match / openWakeWord)
  tts.py        edge-tts voices, streaming playback
  text.py       Devanagari/Latin normalisation for matching
tests/          pytest suite
```
