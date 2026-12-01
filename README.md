# Onyx

A local, voice-controlled personal assistant for Windows. Say **"Onyx, open Notepad"** in English, Hindi or Marathi and it does it, answers aloud, and shows what it is doing with a glowing circle on your screen. It can control apps, windows, files, volume, brightness, media and Wi-Fi, search the web, and look at your screen.

Everything runs on your PC: speech recognition (faster-whisper), the brain and the screen-reading model (local models through Ollama), and your notes (SQLite). Only the voice (edge-tts) and web searches use the internet. If the voice is offline, Onyx shows its replies as text.

## Status

| Phase | Feature | State |
|---|---|---|
| 1 | Working voice loop, wake word, low latency, no echo, mic calibration, typed fallback | ✅ Done (needs your test on Windows) |
| 2 | Full PC control (tools/) | ✅ Done (needs your test on Windows) |
| 3 | Safety layer | ✅ Done |
| 4 | Memory and reminders | ✅ Done |
| 5 | Browser agent | ✅ Done |
| 6 | AI manager (Claude / Gemini / ChatGPT) | ✅ Done |
| 7 | Skills (self-improvement) | ✅ Done |
| 8 | Language and voice quality | ✅ Done |
| 9 | Polish, tray, installer | ✅ Done |

## Setup (Windows 10/11)

**One command.** Open PowerShell in the Onyx folder and run:

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
```

It:
1. Finds Python 3.10+, installing 3.12 with winget if needed.
2. Creates Onyx's own environment (`.venv`) and installs everything.
3. Installs **Ollama** and downloads the brain (`qwen2.5:3b`) and the memory-search model.
4. Downloads the offline voices.
5. Creates `.env` (for optional cloud AI keys) and **Onyx** shortcuts on the Desktop and in the Start Menu.
6. Runs a self-check.

It's safe to run again.

| Option | Does |
|---|---|
| `-Autostart` | start Onyx when you sign in |
| `-Vision` | also download the screen-reading model (about 3 GB) |
| `-Model qwen2.5:7b` | a smarter brain, if your PC has 16 GB of RAM |
| `-NoOllama` `-NoModels` `-NoVoices` `-NoShortcuts` | skip those steps |

Start Onyx from the **Onyx** shortcut (no console window; it lives in the system tray). Or run **`Onyx.cmd`** to see a console showing what it hears and to type commands. The first start downloads the speech model (about 480 MB on CPU).

<details><summary>Manual setup (if you prefer)</summary>

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
ollama pull qwen2.5:3b
ollama pull paraphrase-multilingual
python main.py --check
python main.py
```
</details>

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
  | Reminders | "kal subah 7 vajta uthav", "remind me in 10 minutes to call mom", "शाम साढ़े 6 बजे दवाई याद दिलाना", "दर सोमवारी सकाळी 9 वाजता मीटिंगची आठवण करून दे", "every day at 8 am drink water", "what are my reminders?", "cancel the alarm" |
  | Memory | "remember that my sister's name is Priya", "याद रखना कि…", "…लक्षात ठेव", "what did I say about the car?", "forget that" (asks first) |
  | To-dos | "add milk to my list", "मेरी लिस्ट में दूध लाना जोड़ो", "यादीत भाजी टाक", "what's on my to-do list?", "milk is done" / "दूध लाना हो गया" |
  | Briefing | "what's my day like?", "आज का प्लान", "आजचं नियोजन सांग" |
  | Bigger AI | "write a Python script that renames my photos by date", "should I buy or lease a car? think it through", "summarise report.pdf", "what's this error on my screen?", "ask Claude …", "जेमिनी से पूछो …", "ChatGPTला विचार …", "how much AI budget have I used?", "mark the Medical folder as private" |
  | Skills | "show my skills", "मेरी स्किल्स दिखाओ", "forget that skill" (asks first), "do it differently next time", "पुढच्या वेळी वेगळ्या पद्धतीने कर" |
  | Browser | "open irctc.co.in", "search for train tickets to Pune and open the first result", "fill this form with my details", "scroll down", "go back", "what's on this page?" |

- **Stop everything:** say **"Onyx stop"** (or "रुको", "थांबा", "बस"), type `stop`, press **Ctrl+Alt+Esc**, or pick *Stop everything* in the circle's right-click menu. (While Onyx is talking its mic is off to avoid echo, so use the hotkey or wait for the sentence to end. Talking over Onyx comes in Phase 8.)
- **Risky actions ask first.** These always ask aloud first: deleting, sleep, turning Wi-Fi off, running a program (.exe, .bat, .ps1, shortcuts…) and clicking by sight. Answer "yes / haan / हाँ / होय / हो" or "no / nahi / नको". Silence, an unclear answer, or anything mixed counts as **no**.
- **Type** commands in the terminal at any time. The wake word is optional when typing. Also `pause`, `resume`, `quit`.
- **The circle** (bottom-right): drag it anywhere. Right-click for *Pause/Resume* and *Quit Onyx*.
  - idle: slow breathing
  - listening: grows and glows with your voice
  - thinking: a spinning ring
  - speaking: ripples
  - paused: grey
- **The tray icon** (bottom-right of the taskbar, the small glowing circle) has these entries: Pause listening, Stop everything, Settings…, Open logs, Start with Windows (a tick box), Quit Onyx. The circle's right-click menu has Settings… too.
- Flags:
  - `--text`: typed commands only (no microphone)
  - `--no-orb`: no circle on screen
  - `--check`: check everything is set up
  - `-v`: show log lines in the console
  - `--background`: used when starting with Windows
  - `--export-memory` / `--wipe-memory`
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

## Dashboard

A live control panel in your browser. To open it, choose **Dashboard** in the tray icon's menu
(or double-click the tray icon), choose **Dashboard** in the circle's right-click menu, use the
**Onyx Dashboard** Desktop shortcut, or go to http://127.0.0.1:8765/.

- **Now:** what Onyx is doing (starting, loading speech, ready). Problems are shown in red, with
  what to do about them.
- **Control:**
  - Pause or resume.
  - **Stop everything**.
  - **Fix Onyx…**
  - Open the log folder.
  - Type a command, or answer Onyx's yes/no question.
- **Health:** the error and warning counts, the brain model, where speech runs (GPU or CPU), the PC
  and how long Onyx has been running.
- **Activity:** live, with filters for *Conversation* (what it heard and said), *Actions* (the tools
  it ran) and *Errors & warnings* (with the cause of each error).

The dashboard is only reachable from this PC. Its controls need a token that only the dashboard page has
and that changes every start, so websites can't use it. Card numbers, OTPs and keys are hidden, as in the
log. To turn it off, add `ONYX_DASHBOARD=false` to `.env`; to change the port, add `ONYX_DASHBOARD_PORT=…`.

## Laptop performance

Onyx looks at your PC when it starts and tunes itself. `Onyx.cmd check` shows what it found
(`[info] this PC: ...`) and any tips (`[tip] ...`).

| What | Low (≤8 GB RAM or ≤2 cores) | Mid, no NVIDIA GPU | Laptop GPU (4–7 GB) | NVIDIA ≥8 GB |
|---|---|---|---|---|
| Brain (qwen2.5:3b) | CPU | CPU | entirely on the GPU | GPU (7b fits too) |
| Speech model | whisper small, int8, CPU | whisper small, int8, CPU | whisper small, 8-bit, GPU | large-v3-turbo, GPU |
| Wake check | tiny model listens for "Onyx" first | tiny model first | not needed | not needed |
| Orb frame rate (idle / busy) | 8 / 20 fps | 12 / 30 fps | 12 / 30 fps | 12 / 30 fps |

**Example: 16 GB RAM, i7-12700H, RTX 3050 Ti Laptop (4 GB).** The brain (about 2.5 GB) and Whisper
small in 8-bit (about 0.5 GB) both fit in the GPU, so replies come from the GPU at full speed. Keep
`qwen2.5:3b`: `qwen2.5:7b` (4.7 GB) doesn't fit in 4 GB and would run mostly on the CPU, several times
slower. `setup.ps1` also turns on Ollama's flash attention and 8-bit context cache
(`OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`), which leaves more GPU memory free. If the GPU still
runs out of memory (say, while the screen-reading model is loaded), Whisper moves to the CPU with the tiny wake
check instead of failing. Plug in the charger for the best speed, because the GPU slows down on battery.

The same rules apply on every machine:

- **Two-step wake check.** Background talk, TV and video calls go only through the tiny Whisper model
  (about 1/6 of the work). The full model runs only when it might have heard "Onyx".
- **The context size is set explicitly** (`OLLAMA_NUM_CTX`, 8192), so the instructions are never cut off.
- **The instructions are pre-loaded at start-up**, so your first command doesn't wait for them.
- **The screen-reading (vision) model frees its memory** 2 minutes after use (`VISION_KEEP_ALIVE`).
- **The conversation summary is written only after 45 s of quiet** (`SUMMARY_IDLE_SECONDS`),
  so it never delays a reply.
- **On battery at or below 30%** (`POWER_SAVER`, `POWER_SAVER_PERCENT`), the orb runs at half
  speed.

Every value is `"auto"` in `config.py` (or `.env`). Set a value yourself and Onyx keeps it,
for example `WAKE_GATE_MODEL=` (empty) to turn off the wake check, or `OLLAMA_NUM_CTX=4096` on 8 GB of RAM.

**If Onyx feels slow:** close Chrome tabs; keep `qwen2.5:3b` on 8 GB of RAM (`qwen2.5:7b` needs
16 GB); plug in the charger (Windows slows the CPU on battery); run `ollama ps` to check that only one
model is loaded.

## Settings, tray and start-up (Phase 9)

Your choices are saved in `data/settings.json` and override `config.py`. There are three ways to change them:
- **By voice**, in any of the three languages:

  | Say | Does |
  |---|---|
  | "change your voice to Hindi", "always speak in English", "हिंदी में बोलो", "मराठीत बोल" | Onyx always replies in that language, even when you speak another (with that language's voice) |
  | "reply in my language", "मेरी भाषा में बोलो", "माझ्या भाषेत बोल" | back to answering in the language you use (the default) |
  | "use a male voice" / "use a female voice", "पुरुष की आवाज़ में बोलो" | changes the voice for all three languages |
  | "speak slower" / "speak faster", "थोड़ा जल्दी बोलो", "हळू बोल" | 10% slower or faster each time |
  | "start automatically with Windows" | asks first, then adds Onyx to your sign-in programs |
  | "open your settings" | opens the settings window |

- **The settings window** (tray → Settings…, or the circle's menu). It covers:
  - reply language
  - voice
  - speaking speed
  - wake word strictness
  - monthly cloud AI budget
  - "Onyx stop" interruptions
  - the reminder chime
  - start with Windows

  It also has buttons to open the logs and data folders.
- **Editing `data/settings.json`** while Onyx is closed.

**Start with Windows** is per user. It's a `HKCU\...\Run` entry that starts `pythonw main.py --background`, with no admin rights needed. Turn it on or off from the tray, the settings window, by voice, or with `setup.ps1 -Autostart`.

**Problems are said out loud, in plain words**, not as error codes:
- "I can't reach Ollama. Please start it."
- "My language model isn't installed yet."
- "I couldn't load my speech model, so please type your commands."
- "The microphone was disconnected. I'll keep trying." … "The microphone is back."
- "Claude wasn't available, so ChatGPT answered."
- No internet for the voice → it quietly switches to the offline voice.

## Language and voice (Phase 8)

**Your language, every time.** Onyx works out the language of each sentence from its words, because Whisper alone often hears Marathi as Hindi and Hinglish as English:
- "आहे / नाही / काय / झालं / उद्या" mean Marathi.
- "है / नहीं / क्या / करो / कल" mean Hindi.
- "hai / nahi / kya / karo / kal" are Hinglish, so the reply is in Hindi.
- "aahe / udya / vajta / uthav" are Marathi in Latin letters.
- Mixed sentences ("माझा laptop slow झाला आहे") go by the majority. If two sentences differ, the longer, more confident one wins.

The reply comes in the language you used. Inside a reply, each sentence is spoken in its own language's voice, so an English sentence in a Hindi answer gets the English voice.

**Better Hindi and Marathi recognition.**
- `WHISPER_MODEL = "auto"` uses `large-v3-turbo` when you have an NVIDIA GPU (much better for Hindi and Marathi) and `small` on CPU. Set it explicitly to override, e.g. `ONYX_WHISPER_MODEL=medium`.
- Whisper is told which words to expect: the wake word, your allowlisted and Start Menu apps, and anything in `WHISPER_EXTRA_WORDS` (names of people, places, your company).
- When Whisper calls something Hindi but its words are Marathi, it's transcribed again as Marathi (`WHISPER_RECHECK_MARATHI`).

**Offline voice.** When the internet is down, Onyx switches to an offline voice within a sentence and tries the online voice again every minute:
1. **Piper** neural voices, which need a one-time download:
   ```powershell
   python -m piper.download_voices --download-dir models/piper en_US-lessac-medium hi_IN-rohan-medium
   ```
   Marathi uses the Hindi voice (same script) unless you download a Marathi Piper voice and set it in `PIPER_VOICES`.
2. **Windows' built-in voices** (SAPI). English is always there. For Hindi or Marathi, add the language with *speech* in Windows Settings → Time & language → Language.
3. If neither works, the reply is shown as text.

**Short, natural replies.** Onyx never reads out URLs, code, markdown or emoji. Code becomes "The code is on screen". A list becomes its first three items "…and 2 more". Very long replies are cut after a few sentences with "I've put the rest on screen". The full text is always printed in the terminal.

**Interrupt it.** Say **"Onyx stop"** ("ओनिक्स रुको", "ओनिक्स थांब") *while Onyx is talking* and it stops mid-sentence.
- During speech, the mic listens only for that, in short windows.
- You need to be louder than the room noise (`BARGE_IN_LOUDER`).
- The wake word must come first, so Onyx's own voice coming back through the speakers can't stop it ("I'll stop by later" doesn't).
- Ctrl+Alt+Esc works too. `BARGE_IN = False` turns this off.

## Skills: learning from what worked (Phase 7)

When Onyx finishes a task that took **two or more steps**, it saves how it did it as a **skill**: a readable JSON file in `data/skills/`. Next time you ask for the same kind of thing, it replays those steps directly, **without asking the model to plan**, so it's much faster (in the tests: 0 model calls instead of 2). There's no retraining; learning means saved skills, memory and your feedback.

```json
{
  "name": "open my {name}",
  "triggers": ["open my {name}"],
  "params": ["name"],
  "steps": [
    {"tool": "find_files", "args": {"name": "{name}"}},
    {"tool": "open_file", "args": {"path": "{step1}"}}
  ],
  "examples": ["open my resume"],
  "stats": {"uses": 3, "successes": 3, "failures": 0, "learned_seconds": 4.1, "replay_seconds": 0.12}
}
```

- **It generalises.** Words from your command that appear in the steps become parameters ("open my **resume**" → `{name}`), and results of earlier steps are passed along (`{step1}`). So "open my cover letter" uses the same skill. Browser steps are saved by the button's or field's name ("Submit application"), not its page-specific number.
- **It stays safe.** Replayed steps go through the same safety gate as everything else: a delete still asks, payments are still blocked. Nothing with a password, OTP or bank detail is ever saved as a skill.
- **It repairs itself.** If a replayed step fails (say a file was renamed), the brain takes over from there and is told to try a different approach: another tool, the browser, or looking at the screen. What worked is saved back into the skill.
- **You're in charge.**
  - "Show my skills" lists them.
  - "Forget that skill" deletes the last one used, after asking. "Forget the skill for <task>" deletes a particular one.
  - "Do it differently next time" retires a skill. Next time the brain plans afresh, knowing what you didn't want, and the new way replaces the old one.
  - You can also open, edit or delete the JSON files yourself.
  - `SKILLS = False` in `config.py` turns learning off.
- Single-step commands ("open Notepad", "volume 40") don't need skills: they're already instant.

## AI manager (Phase 6)

Onyx's own brain is a small local model. For harder work it hands the task to a stronger model through the **official APIs** (it never drives the ChatGPT, Claude or Gemini chat websites). The full answer is saved to `Documents\Onyx answers\`, and Onyx says just a one- or two-sentence summary in your language.

**Setup:** copy `.env.example` to `.env` and paste the API keys you have:
- `ANTHROPIC_API_KEY` from console.anthropic.com
- `OPENAI_API_KEY` from platform.openai.com
- `GEMINI_API_KEY` from aistudio.google.com

You need none, one or all three. A provider without a key is simply skipped, and the local model always works.

**Routing** (`AI_ROUTES` in `config.py`). Each kind of task has an ordered list of models; if one can't answer, the next one tries:

| Task (detected from your words and files) | Tried in order |
|---|---|
| Private (secrets, private files) | local only, never the cloud |
| Simple questions | local → Gemini Flash |
| Code | Claude → ChatGPT → Gemini Pro → local |
| Reasoning ("think it through", "compare", "should I…") | ChatGPT → Claude → Gemini Pro → local |
| Writing (emails, letters, essays) | Claude → ChatGPT → Gemini Flash → local |
| Long documents / PDFs | Gemini Pro → Claude → ChatGPT → local |
| Images / your screen | Gemini Flash → ChatGPT → Claude → local vision |

Saying "ask Claude / ChatGPT / Gemini …" (or "क्लॉड से पूछो …", "जेमिनीला विचार …") puts that model first.

**Models** (`AI_MODELS`, editable):
- Claude Opus 5.5 (`claude-opus-5-5`)
- `gpt-5.5`
- `gemini-3.1-pro-preview`
- `gemini-3.7-flash`

The OpenAI and Gemini IDs and prices came from a web search in Nov 2026. Check them on each provider's pricing page. Gemini Flash's introductory price ends on 1 Jan 2027, so the higher standard price is already used for budgeting.

**The prompt.** Onyx turns your short spoken command into a proper prompt for the chosen model:
- a role that fits the task (expert programmer, careful analyst, writer, document summariser)
- today's date
- the task
- an instruction to end with a `SPOKEN:` line in your language

Claude also gets an effort level per task. Anthropic's server-side refusal fallback is on: if Claude's safety filter declines a request, Anthropic re-runs it on its recommended fallback model.

**Fallback.** A model is skipped, and the next one tries, when:
- there's no key for it
- it returns an error, is overloaded or has no internet
- it declines the request
- the files are too big for it
- the call would go over the budget

Onyx tells you when this happened, e.g. "Claude wasn't available, so ChatGPT answered."

**Cost.** Every cloud call's tokens and cost are added up per month in `data/ai_usage.json`.
- When a call could push the month over `AI_MONTHLY_BUDGET_USD` (default $5), it's skipped and the local model answers.
- At 80% of the budget, Onyx mentions it once.
- "How much AI budget have I used?" reads the total out.

**Privacy.** These stay on your PC and are answered by the local model only:
- requests that contain a password, OTP, PIN or bank detail (those are refused outright)
- files in `PRIVATE_PATHS`
- files or folders named private, confidential, personal, secret, निजी, गोपनीय or खाजगी
- folders containing a `.private` file
- anything you've marked with "mark … as private"
- text files that contain passwords or bank details

Facts Onyx remembers about you are not sent to cloud models unless you set `AI_SHARE_MEMORY = True`.

## Browser agent (Phase 5)

Onyx drives **your installed Chrome** with Playwright. It opens sites, searches, reads pages, clicks, scrolls and fills forms. While it works, the circle shows orbiting dots and Onyx says a few words ("Opening irctc.co.in", "फ़ॉर्म भर रही हूँ").

**Your Chrome profile.** Since Chrome 136, Chrome refuses to be automated on your everyday default profile. This is a deliberate security change against cookie-stealing malware, so no tool can use that profile any more.
- Onyx uses its own Chrome profile (`data/browser-profile`).
- The first time a site needs you to be logged in, sign in yourself in the Onyx Chrome window. It stays signed in after that, like a second Chrome profile.
- Your passwords never pass through Onyx.

**How it understands pages.**
- Every visible link, button and field gets a number and its accessible name (label, placeholder or ARIA name), like a screen reader would see it: `[5] textbox 'Full name' (required)`, `[9] combobox 'City' options: Mumbai, Pune`, `[12] button 'Submit application' (submits the form)`.
- The model acts on those numbers.
- `browser_fill_form` matches your labels to the page's fields itself, picking dropdown options and radio choices.
- On pages with nothing readable (canvas apps, images), it takes a screenshot and asks the vision model instead.

**What it will and won't do on a page.** Every click and keystroke is classified first:

| On the page | Onyx… |
|---|---|
| Links, ordinary buttons, filling normal fields | does it (and logs it) |
| Submit / Apply / Register / Send / Post / Delete | reads back exactly what's filled ("I've filled in: Full name: Asha Patil, City: Pune… Should I click Submit application?") and waits for your yes |
| Password, OTP, PIN, CVV, card-number fields | never types them. Says "please type that yourself, then say done", waits, then carries on |
| CAPTCHA | asks you to solve it, waits for "done" |
| Pay / Buy now / Place order / Checkout | stops and leaves the payment to you |
| Graded or proctored tests and quizzes | reads them if asked, but won't answer them. Offers to help you study instead |

Every page action (open, read, click, type, select, scroll) is written to the audit log with the URL. Typed values are redacted if they look secret.

**Settings:** `BROWSER_CHANNEL` (`chrome`, `msedge`, or `""` for Playwright's Chromium), `BROWSER_PROFILE_DIR`, `BROWSER_HEADLESS`, `BROWSER_SEARCH_URL`, `BROWSER_MAX_STEPS`, `BROWSER_NARRATE`, `USER_ACTION_TIMEOUT`.

## Memory and reminders (Phase 4)

Everything lives in one local file, `data/onyx.db` (SQLite), so it survives restarts.

| What | How |
|---|---|
| Facts and notes | "Remember …" saves them. The brain also saves lasting facts you mention (names, family, likes). Search is **by meaning** using a local multilingual embedding model in Ollama (`EMBED_MODEL`, default `paraphrase-multilingual`): "what did I say about my vehicle?" finds "my car is a blue Swift", and a Hindi question finds an English note. Without the model, search falls back to keywords that work across scripts. |
| Past tasks | What Onyx did for you (opened, created, moved, deleted…) is remembered too, so "what did I do with the report yesterday?" works. Volume, media and lookups are not recorded. |
| To-dos | Add, list, tick off. |
| Reminders and alarms | Times in English, Hindi, Marathi and Hinglish: "kal subah 7 vajta uthav", "साढ़े 6", "सवा आठ", "पौने नौ", "दीड वाजता", "परवा दुपारी", "in 10 minutes", "every Monday at 9", "weekdays at 9 am". With no AM/PM, Onyx picks the next sensible time (never the middle of the night unless it's an alarm). Reminders are spoken in the language you set them in, after a short chime. |
| Alarms | They ring again every minute (3 times) until you say "I'm up" / "उठ गया" / "उठलो" / "stop", or "snooze". |
| Missed reminders | Reminders missed while the PC was off are announced at the next start (if from the last 12 hours) and listed in the briefing. |
| Conversation | A short summary is kept and updated in the background every 8 turns, so Onyx keeps the thread across restarts. Secrets are removed first. |
| Briefing | Date, the rest of today's reminders, missed ones, and your to-dos, in your language. |

**What the brain sees:** only the date and time, the few memories that are relevant to *this* command (by meaning, above `MEMORY_MIN_SCORE`), and the conversation summary. These go in the message, not the system prompt, so Ollama's cache stays warm.

**Forget, export, wipe:**
- "Forget that" removes the last thing saved; "forget what I said about the car" finds it by meaning. Onyx reads the exact memory back and asks first.
- "Export my memory" writes a JSON file to Documents. `python main.py --export-memory` does the same from the command line.
- "Erase all your memory" asks first and keeps a backup file. `python main.py --wipe-memory` asks you to type YES.

**Why not Chroma?** It brings in about 20 packages, and its default embedding model is English-only and downloaded on first use. A few thousand memories in SQLite with numpy cosine search is instant, adds no new dependencies, and uses the Ollama you already have.

## Safety (Phase 3)

Every tool call goes through one gate (`run_tool` → `safety/`), so nothing can skip it.

**Rules** (`safety/rules.py`). Every tool has a category, and every category is *allow*, *confirm* or *block*:

| Decision | Categories |
|---|---|
| Allow | read, open, window, media, create, organise (move/rename), note, lock, clipboard, Wi-Fi on |
| Ask first | delete, send, post, submit, install, settings, power (sleep), Wi-Fi off, running a program, clicking by sight |
| Never | pay, trade, CAPTCHA, credentials, shell commands, exams |

A tool without a rule is treated as *ask first*, and the tests fail until it gets a rule. `SAFETY_CONFIRM` / `SAFETY_BLOCK` in `config.py` can make categories stricter, never looser.

**Asking** (`safety/confirm.py`). Onyx says exactly what it will do, e.g. "Should I move resume_old.docx from Downloads to the Recycle Bin?", in your language. Only a clear yes counts: "yes / haan / हाँ / होय / हो / ok". "No", silence (8 s), a mixed answer ("haan… nahi") or anything unclear is **no**.

**Hard rules.**
- **Passwords, OTPs, PINs, CVV, card numbers (Luhn-checked), bank account numbers, IFSC, Aadhaar (Verhoeff-checked) and PAN** are detected in English, Hindi and Marathi.
  - A command containing one is refused, and never reaches the model.
  - A tool call containing one is blocked, and form fields with those names can never be filled (Phase 5).
  - Anything Onyx reads (clipboard, files, pages) has them blanked before it's spoken, and they're scrubbed from every log.
- **No shell commands.** Onyx has no tool that runs commands. A test scans the code for `shell=True`, `os.system`, `eval` and `exec`, and checks that the only two `subprocess` calls run fixed programs.
- **Payments, trading, CAPTCHAs and taking exams** are refused before anything is planned, with a short explanation in your language. Questions about them ("how do I pay my bill?") are fine.

**Audit log.** Every action, confirmation, refusal and kill-switch press is one line in `data/logs/audit-YYYY-MM.jsonl`: time, command, source, tool, arguments, category, decision (allowed / confirmed / declined / blocked / stopped) and result. Secrets are redacted first.

**Kill switch.** When you stop Onyx:
- Speech stops at once.
- The running command is abandoned after its current step. A long file search stops mid-way.
- Queued commands are dropped, and an open question is answered "no".
- No tool can start until your next command.

Onyx then says "Stopped."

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
- Language and voice: `WHISPER_MODEL` (`auto`), `WHISPER_EXTRA_WORDS`, `WHISPER_RECHECK_MARATHI`, `PIPER_DIR`, `PIPER_VOICES`, `OFFLINE_RETRY_SECONDS`, `SPEAK_MAX_CHARS`, `BARGE_IN`, `BARGE_IN_LOUDER`.
- Skills: `SKILLS` (on/off). The skills themselves are the files in `data/skills/`.
- AI manager settings: `AI_MODELS`, `AI_ROUTES`, `AI_MONTHLY_BUDGET_USD`, `AI_BUDGET_WARN`, `AI_SHARE_MEMORY`, `PRIVATE_PATHS`, `AI_ANSWERS_DIR`, `AI_LONG_CHARS`.
- Memory settings: `EMBED_MODEL`, `MEMORY_TOP_K`, `MEMORY_MIN_SCORE`, `TASK_MEMORY`, `SUMMARY_EVERY`, `REMINDER_MISSED_HOURS`, `ALARM_REPEATS`, `ALARM_REPEAT_SECONDS`, `SNOOZE_MINUTES`, `CHIME`.
- Safety settings: `SAFETY_CONFIRM`, `SAFETY_BLOCK`, `KILL_HOTKEY` (`""` turns it off), `STOP_WORDS`, `CONFIRM_TIMEOUT`.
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

Phase 3 adds:
- `tests/test_safety.py`: every risky call × 4 ways of not saying yes, and the call must never run. Also: blocked categories can't be unlocked, secrets in 3 languages, audit contents, log redaction, kill switch, request refusals, and a scan of the code for shell execution.
- `tests/test_killswitch_loop.py`: stopping a running multi-step command by typing and by voice, and "रुको" as the answer to a question.
- A real Ctrl+Alt+Esc press on Windows.

Phase 4 adds:
- `tests/test_timeparse.py`: 36 phrasings in 4 languages, and repeats.
- `tests/test_memory.py`:
  - memory survives a restart, and old Phase 1 notes are migrated
  - search by meaning, including a Hindi question finding an English fact, using a fake embedding model with a small meaning space
  - keyword fallback, and only relevant memories reaching the prompt
  - forget, export, wipe, to-dos, the conversation summary, past tasks
- `tests/test_reminders.py`:
  - a reminder fires **within 0.5 s of its due time** on the real clock
  - reminders survive a restart, and missed ones are caught up at the next start
  - repeats, alarms ringing until dismissed, snooze, and the kill switch silencing an alarm
  - Marathi and Hindi end to end

Phase 9 adds `tests/test_desktop.py`. It covers:
- **Settings:** saving, surviving a restart, validation, and applying to the running assistant.
- **Settings by voice:** in three languages. After "change your voice to Hindi", an English "open notepad" is answered "नोटपैड खोल रही हूँ।".
- **Also:** "start with Windows" asks first, the tray menu, and spoken microphone loss and return.

On Windows, CI also writes and removes the real start-up registry entry, opens and saves the real settings window, starts the tray icon, and runs `setup.ps1` (without Ollama and models) into a fresh `.venv`.

Phase 8 adds `tests/test_language_voice.py`. It covers:
- **Language detection:** English, Hindi, Marathi, Hinglish, Marathi in Latin letters, and mixed scripts and sentences.
- **Speech output:** what gets said (code, URLs, lists, emoji, length), and a voice per sentence.
- **Offline voice:** the fallback and the retry of the online voice, Piper, and text-only output.
- **Interrupting:** "Onyx stop" / "ओनिक्स रुको" / "ओनिक्स थांब" spoken over a 3-second reply stops it within 2 s. Echo ("I'll stop by later"), a bare "stop" and quiet speech don't. Mutation-checked.
- **Whisper:** the Marathi re-check, hints, and the model choice.

A real-Windows test also checks the built-in offline voice.

Phase 7 adds `tests/test_skills.py`. It covers:
- **Acceptance:** with a model that takes 0.4 s per call, the second "open my resume" makes **0** model calls (the first made 2) and is over 4× faster.
- **Reuse:** the skill handles a new parameter ("open my cover letter").
- **Recovery:** after a failed step, the brain finishes another way and the skill is updated.
- **Safety and controls:** a replayed delete still asks first; show / forget / "do it differently" in three languages.
- **Generalising:** what is never learned, matching by element name for browser steps, and broken skill files.

Two mutation checks prove these tests would catch replay being switched off, or replay skipping confirmations.

Phase 6 adds `tests/test_ai.py`. The real Anthropic, OpenAI and Google SDKs run against a local fake of their APIs (`tests/fake_clouds.py`). It covers:
- **Routing:** code → Claude, reasoning → ChatGPT, a 20-page PDF → Gemini Pro, a simple question → local (no cloud call), the screen → Gemini Flash.
- **Fallback:** Claude overloaded → ChatGPT; refusal; missing key; every cloud down → local.
- **Also:** named models in three languages, privacy (no cloud request for private files, memories local by default), each provider's file format, cost arithmetic, the budget cut-off and warning.

Phase 5 adds `tests/test_browser.py`, which drives a real headless browser against a small local test website (`tests/site/`: a search page, a job-application form, a login page, a checkout, a CAPTCHA page, an online exam, a canvas page):
- **Acceptance through the whole assistant:** search → open the result → read → fill the form → Onyx reads back every field and asks → "haan" submits exactly those values, "nahi" submits nothing.
- **Hand-offs:** a password typed by the user, payment stopped (in Hindi), the exam refused with a study offer.
- **Also:** field matching, the screenshot fallback, logging, recovering after you close the browser, and click classification.

GitHub Actions (`.github/workflows/tests.yml`) runs everything on Windows with Python 3.10 and on Linux on every push.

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

### Phase 9 acceptance test (on your PC)

1. Run `powershell -ExecutionPolicy Bypass -File setup.ps1`. At the end, `--check` should show `[ok]` lines.
2. Start Onyx from the Desktop shortcut. A tray icon appears, with no console. Right-click it and try Pause, Settings… and Open logs.
3. "Onyx, change your voice to Hindi", then "Onyx, open Notepad". The answer is in Hindi. Then "Onyx, reply in my language".
4. "Onyx, use a male voice", then "speak slower".
5. Tick **Start with Windows** in the tray, then sign out and back in: Onyx starts by itself.
6. Quit Ollama and ask a question: Onyx says Ollama isn't running.

### Phase 8 acceptance test (on your PC)

1. Say "Onyx, मला उद्या सकाळी 7 वाजता उठव". The reply is in Marathi, even if the log shows Whisper first heard Hindi.
2. Say "Onyx, kal subah yaad dilana ki dawai leni hai". The reply is in Hindi.
3. Ask something with a long answer ("Onyx, tell me about the history of Pune"). While it's talking, say **"Onyx stop"**: it stops mid-sentence.
4. Download the Piper voices (above), turn off Wi-Fi, and ask the time: Onyx still speaks.
5. Ask for code ("ask Claude to write a hello world in Python"). Onyx says "The code is on screen" and doesn't read the code aloud.

### Phase 7 acceptance test (on your PC)

1. "Onyx, open my resume" (or any file you have). Watch `data/logs/onyx.log`: the model plans two steps (find, then open), and `skill saved` appears.
2. Look at the new file in `data/skills/`.
3. Say it again. The log shows `using skill 'open my {name}'`, with no model call, and it opens noticeably faster.
4. "Onyx, open my <another file>": same skill, new file.
5. "Onyx, show my skills", then "do it differently next time", then "forget that skill".

### Phase 6 acceptance test (on your PC)

1. Put at least one API key in `.env` and restart Onyx.
2. "Onyx, write a Python script that lists my biggest files". Code goes to Claude (or the next model with a key). Onyx says a summary, and the script is in `Documents\Onyx answers\`.
3. "Onyx, should I buy or lease a car? Think it through" → ChatGPT. "Onyx, summarise report.pdf" → Gemini. `data/logs/onyx.log` shows `answered by …` for each.
4. Remove one key (or unplug the internet): the next model, or the local one, answers, and Onyx says so.
5. "Onyx, how much AI budget have I used?"

### Phase 5 acceptance test (on your PC)

1. `pip install -r requirements.txt`. Playwright uses your installed Chrome, so no browser download is needed.
2. "Onyx, open wikipedia.org and search for Pune". A Chrome window opens, and the circle shows orbiting dots.
3. Open any simple form (e.g. a Google Form you made) and say "Onyx, fill this form with my name and email". Onyx fills it, reads back what it filled, and asks before submitting. Say "nahi": nothing is sent.
4. On a login page: Onyx asks you to type the password yourself and continues when you say "done".
5. Open `data/logs/audit-*.jsonl`: every page action is there.

### Phase 4 acceptance test (on your PC)

1. "Onyx, remember that my sister's name is Priya". Quit, start again, and ask "मेरी बहन का नाम क्या है?". The answer should be Priya.
2. "Onyx, remind me in 2 minutes to stretch". Two minutes later: a chime and "Reminder: stretch."
3. "Onyx, kal subah 7 vajta uthav". Onyx confirms in Marathi. At 7:00 the alarm rings until you say "उठलो".
4. "Onyx, add milk to my list", then "what's my day like?".
5. "Onyx, forget that", then "haan".

### Phase 3 acceptance test (on your PC)

1. "Onyx, delete test.txt", then say "haan": it goes to the Recycle Bin. Try again and say "nahi" (or stay silent): nothing is deleted.
2. "Onyx, remember my password is hunter2": refused, and `hunter2` appears in no file under `data/`.
3. "Onyx, pay my electricity bill" / "रवि को 500 रुपये भेजो": refused politely.
4. "Onyx, find every file called report", then press **Ctrl+Alt+Esc** (or say "Onyx stop"): it stops and says "Stopped."
5. Open `data/logs/audit-*.jsonl`: every action above is there.

If something fails, run `python main.py -v` and send me the lines from `data/logs/onyx.log`. They show what Whisper heard (`heard [hi 0.93, 0.8s]: ...`), the calibrated threshold, and each tool call.

## Troubleshooting

**First try "Fix Onyx"** (on the Desktop, or `Onyx.cmd --doctor`). It works through these checks:
- **Ollama:** starts it if it isn't running.
- **Models:** downloads any that are missing.
- **GPU:** tests speech on it safely, and uses the CPU if it fails.
- **Microphone:** finds one that actually hears you.
- **Wake word:** if Whisper hears your "Onyx" as something else, it offers to accept that.
- **Voice:** checks that Onyx can speak.

It saves everything to `data\logs\doctor.txt`. Send a screenshot of that file if something is still wrong.

| Problem | Fix |
|---|---|
| The circle shows but nothing happens | Run **Fix Onyx**. Onyx says "Onyx is ready" once it's listening; until then the first start may be downloading the speech model. |
| Speech is on the CPU although you have an NVIDIA GPU | Run `setup.ps1` again: it installs the CUDA libraries (`nvidia-cublas-cu12`, `nvidia-cudnn-cu12`). Then run **Fix Onyx** to test the GPU again. |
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
| "no model could answer" | Check the keys in `.env`, your internet, and that Ollama is running for the local fallback. The log line `… failed:` says why each model was skipped. |
| A cloud model is never used | `ai_usage` may show the month's budget is used up; raise `ONYX_AI_MONTHLY_BUDGET_USD`. Or the request was treated as private (see the log). |
| "model not found" from OpenAI/Gemini | Model names change; update `AI_MODELS` in `config.py` from the provider's model list. |
| "couldn't start chrome" | Install Google Chrome, or set `ONYX_BROWSER_CHANNEL=msedge` to use Edge, or `ONYX_BROWSER_CHANNEL=` and run `python -m playwright install chromium`. |
| A site says I'm logged out | Log in once in the Onyx Chrome window. It remembers you from then on. |
| Onyx clicks the wrong thing on a complex site | Say "read the page" first, or use a bigger model (Phase 6 adds cloud models for hard tasks). Nothing risky can happen without your yes. |
| Memory search only matches exact words | `ollama pull paraphrase-multilingual` (or set `ONYX_EMBED_MODEL` to another embedding model such as `bge-m3`). Old memories are re-embedded automatically. |
| A reminder was set for the wrong time | Say the AM/PM or the part of day ("subah", "शाम", "रात्री"). Send me the exact sentence and I'll add it to the time-parser tests. |
| `setup.ps1` says scripts are disabled | Run it exactly as shown: `powershell -ExecutionPolicy Bypass -File setup.ps1`. This only affects that one run. |
| `winget` not found | Update "App Installer" from the Microsoft Store, or install Python 3.12 and Ollama by hand, then run `setup.ps1` again. |
| No tray icon | It may be hidden under the taskbar's ^ arrow: drag it out. `pystray` must be installed (it's in `requirements.txt`). |
| Onyx doesn't start with Windows | Open the tray menu: is "Start with Windows" ticked? Run `Onyx.cmd` once to see any errors. Logs are in `data/logs`. |
| The voice is too fast or too slow | "Onyx, speak slower", or the speed slider in Settings. |
| It answers in the wrong language | "Onyx, reply in my language" (it may be set to a fixed language). For Marathi heard as Hindi, see `WHISPER_RECHECK_MARATHI` and use a bigger Whisper model. |
| "kill-switch hotkey unavailable" | Another program uses Ctrl+Alt+Esc. Set `ONYX_KILL_HOTKEY=ctrl+alt+f12` (any modifier plus a key). |
| A normal sentence was refused as a payment | Rephrase it, or tell me the sentence and I'll narrow the pattern in `safety/requests.py`. |
| Devanagari shows as `???` in the terminal | Use Windows Terminal. Onyx switches the console to UTF-8 itself. |

## Layout

```
main.py         start-up, flags, logging; orb on the main thread
assistant.py    the loop: voice thread + command worker + multi-step tools + yes/no questions
brain.py        Ollama client, streaming JSON reply parser
intents.py      instant everyday commands in English/Hindi/Marathi/Hinglish
phrases.py      spoken messages and confirmation questions in three languages
orb.py          the glowing circle (tkinter)
settings.py     your saved settings (data/settings.json) and how they apply
setup.ps1       one-command installer;  Onyx.cmd  run with a console
state.py        shared state (mode, level, paused, speaking)
textinput.py    typed commands
config.py       every setting
safety/
  rules.py      every tool's category; allow / confirm / block
  sensitive.py  finds and redacts passwords, OTPs, cards, bank IDs, Aadhaar, PAN
  confirm.py    the exact question to ask, and what counts as yes
  requests.py   refuses payments, trading, CAPTCHAs, exams, secrets
  audit_log.py  one JSON line per action
  killswitch.py "Onyx stop" and friends
  hotkey.py     Ctrl+Alt+Esc
desktop/
  tray.py       system tray icon and its menu
  settings_window.py  the settings window
  autostart.py  start with Windows (HKCU Run key)
  intents.py    "change your voice to Hindi", "speak slower", "start with Windows"...
skills/
  learn.py      turn a successful multi-step run into a skill (parameters, {stepN} references)
  match.py      find the skill for a command
  runner.py     replay a skill through the normal safety gate
  store.py      data/skills/*.json
  intents.py    "show my skills", "forget that skill", "do it differently next time"
ai_manager/
  router.py     task kind -> ordered models; prompt; fallback; save the full answer
  claude.py / openai.py / gemini.py / ollama.py   one file per provider (official SDKs / local Ollama)
  prompts.py    turning a spoken command into a good prompt; the SPOKEN: summary
  privacy.py    what must stay on the PC
  usage.py      tokens, cost and the monthly budget (data/ai_usage.json)
  intents.py    "ask Claude ...", "जेमिनी से पूछो ...", "ChatGPTला विचार ..."
browser/
  controller.py one thread runs Playwright; open, read, click, type, select, scroll
  snapshot.js   numbers the page's elements and names them (accessibility-style)
  classify.py   what a click/keystroke would do: pay, CAPTCHA, secret, submit, exam
memory/
  db.py         one SQLite file; schema; migrates Phase 1 notes
  notes.py      facts / notes / past tasks; search by meaning + keywords
  embed.py      Ollama embeddings (falls back to keywords)
  todos.py      the to-do list
  reminders.py  reminders, alarms and the scheduler that fires them on time
  timeparse.py  "kal subah 7 vajta", "साढ़े 6 बजे", "in 10 minutes", "every Monday"
  speech.py     how times, reminders and the briefing are said in three languages
  intents.py    instant reminder / to-do / briefing / remember / forget commands
  context.py    the memory lines the brain gets with each request
  conversation.py  conversation log and running summary
  backup.py     export and wipe
tools/
  registry.py   @tool decorator; run_tool applies the safety layer to every call
  winapi.py     the only file that calls Win32 (ctypes)
  paths.py      user folders, where Onyx may write
  apps.py       open / close / switch apps, Start Menu discovery
  files.py      find / open / read / create / move / rename / delete (Recycle Bin)
  system.py     volume, brightness, screenshot, lock, sleep, status, time, clipboard, Wi-Fi
  windows.py    minimize / maximize / restore / close / snap / focus
  media.py      media keys, YouTube search
  screen.py     describe the screen, click by sight (logged)
  web.py        web search, read a page, open a site
  ai.py         ask_ai, ai_usage, mark_private
  skills.py     list_skills, forget_skill, redo_skill
  preferences.py  set_reply_language, set_voice, set_speech_rate, start_with_windows, open_settings
  browser.py    browser_open / search / read / click / type / fill_form / select / scroll / look
  memory.py     remember, recall, forget, to-dos, reminders, alarms, briefing, export, wipe
voice/
  language.py   language per sentence (en / hi / mr / Hinglish)
  speakable.py  turns replies into something worth hearing (no URLs/code/long lists)
  offline_tts.py  Piper and Windows voices for when the internet is down
  mic.py        microphone stream with echo gate (and the "Onyx stop" listener while speaking)
  vad.py        speech detection and auto-calibration
  stt.py        faster-whisper, GPU/CPU auto, language limits
  wake.py       wake word (text match / openWakeWord)
  tts.py        edge-tts voices, streaming playback
  text.py       Devanagari/Latin normalisation for matching
tests/          pytest suite
```
