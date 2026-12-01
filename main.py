"""Start Onyx.

    python main.py            voice + orb + typed commands
    python main.py --text     typed commands only (no microphone)
    python main.py --no-orb   no circle window
    python main.py --check    check Ollama, mic, speech, then exit
"""
from __future__ import annotations

import argparse
import logging
import logging.handlers
import signal
import sys
import threading

import config
import phrases
import textinput
from state import state

log = logging.getLogger("onyx")


class RedactSecrets(logging.Filter):
    """No password, OTP or card number ever reaches a log file or the console."""

    def filter(self, record: logging.LogRecord) -> bool:
        from safety.sensitive import redact
        try:
            msg = record.getMessage()
        except Exception:
            return True
        clean = redact(msg)
        if clean != msg:
            record.msg, record.args = clean, ()
        return True


def setup_logging(verbose: bool) -> None:
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fileh = logging.handlers.RotatingFileHandler(config.LOG_DIR / "onyx.log", maxBytes=2_000_000,
                                                 backupCount=3, encoding="utf-8")
    fileh.setFormatter(fmt)
    fileh.addFilter(RedactSecrets())
    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("  [%(name)s] %(message)s"))
    console.setLevel(logging.INFO if verbose else logging.WARNING)
    console.addFilter(RedactSecrets())
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(fileh)
    root.addHandler(console)
    from desktop.dashboard import activity
    root.addHandler(activity)  # what the dashboard shows
    for noisy in ("faster_whisper", "httpx", "urllib3", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def utf8_console() -> None:
    """Windows consoles default to a code page that can't print Devanagari."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleCP(65001)
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except Exception:
            pass


def check() -> int:
    """Report what works and what doesn't."""
    from perf import hardware
    hw = hardware.apply()
    print(f"[info] this PC: {hw.describe()}")
    for tip in hardware.advice(hw):
        print(f"[tip]  {tip}")
    from brain import Brain, BrainError
    from voice.mic import MicError, Microphone
    from voice.stt import pick_device
    ok = True
    try:
        Brain().check()
        print(f"[ok]   Ollama running, model {config.OLLAMA_MODEL} installed")
    except BrainError as e:
        ok = False
        print(f"[fail] {e}")
    mic = Microphone(state)
    try:
        mic.start()
        frames = mic.record(1.0)
        mic.stop()
        print(f"[ok]   microphone ({len(frames)} frames in 1 s)")
    except MicError as e:
        ok = False
        print(f"[fail] {e}")
    from voice import stt
    device, compute = pick_device()
    name = stt.cpu_model_name() if device == "cpu" else stt.model_name(device)
    print(f"[info] speech model: whisper {name} on {device}/{compute}")
    if stt.gpu_note:
        print(f"[info] the GPU isn't used for speech: {stt.gpu_note[:200]}")
        print("[tip]  run setup.ps1 again to install the CUDA libraries, then Onyx.cmd --doctor")
    try:
        from voice.tts import EdgeSynth
        pcm, sr = EdgeSynth().synthesize("Onyx check.", "en")
        print(f"[ok]   online voice ({len(pcm) / sr:.1f} s of audio)")
    except Exception as e:
        ok = False
        print(f"[fail] voice: {e}")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Onyx personal assistant")
    ap.add_argument("--text", action="store_true", help="typed commands only, no microphone")
    ap.add_argument("--no-orb", action="store_true", help="don't show the circle")
    ap.add_argument("--check", action="store_true", help="check dependencies and exit")
    ap.add_argument("--doctor", action="store_true",
                    help="find and fix problems (starts Ollama, downloads models, finds your mic, ...)")
    ap.add_argument("-v", "--verbose", action="store_true", help="show log messages in the console")
    ap.add_argument("--export-memory", nargs="?", const="", metavar="FILE",
                    help="save everything Onyx remembers to a JSON file and exit")
    ap.add_argument("--wipe-memory", action="store_true", help="erase all memory (asks first; keeps a backup)")
    ap.add_argument("--background", action="store_true",
                    help="started with Windows: no console, controlled from the tray icon and by voice")
    args = ap.parse_args()

    utf8_console()
    setup_logging(args.verbose)
    from orb import enable_dpi_awareness
    enable_dpi_awareness()  # real pixels: screenshots and clicks line up on scaled displays
    if args.check:
        return check()
    if args.doctor:
        import doctor
        code = doctor.run()
        if sys.stdin and sys.stdin.isatty():
            try:
                input("\nPress Enter to close.")
            except EOFError:
                pass
        return code
    if args.export_memory is not None:
        from memory import backup
        print(f"  Saved to {backup.export(args.export_memory or None)}")
        return 0
    if args.wipe_memory:
        from memory import backup
        c = backup.counts()
        answer = input(f"  Erase {sum(c.values())} memory items (facts, to-dos, reminders, conversation)? "
                       "Type YES to confirm: ")
        if answer.strip() != "YES":
            print("  Nothing erased.")
            return 1
        print(f"  Erased. Backup kept at {backup.wipe()}")
        return 0

    import settings
    settings.load()  # your saved choices (voice, reply language, ...) override config.py
    from perf import hardware
    hw = hardware.apply()  # fit "auto" settings to this PC (RAM, cores, GPU, battery)
    log.info("profile: %s", hw.describe())
    if args.background:
        config.TEXT_INPUT = False

    from assistant import Assistant
    from brain import Brain, BrainError
    from voice.mic import Microphone
    from voice.tts import Speaker

    speaker = Speaker(state)
    brain = Brain()
    mic = None if args.text else Microphone(state)
    assistant = Assistant(state, speaker, brain, mic=mic)

    def status(text: str) -> None:
        """Shown beside the circle and in the tray tooltip (a leading "!" marks a problem)."""
        state.status = text
        print("  " + text)
        (log.warning if text.startswith("!") else log.info)("status: %s", text)
        _refresh_tray()

    ui: dict = {}

    def _refresh_tray() -> None:
        tray = ui.get("tray")
        if tray is not None and tray.icon is not None:
            tray.refresh()

    def startup() -> None:
        try:
            _startup()
        except Exception as e:
            log.exception("start-up failed")
            status(f"! Onyx couldn't start: {e}. Right-click the circle > Fix Onyx.")

    def _startup() -> None:
        """Slow start-up work, off the main thread so the orb animates meanwhile."""
        state.set_mode("thinking")
        status("Starting…")
        if config.SAY_READY:
            speaker.say(phrases.say("starting", config.DEFAULT_LANG), config.DEFAULT_LANG)
        import doctor
        status("Checking the brain (Ollama)…")
        problem = doctor.ensure_brain(brain, progress=lambda m: status(m.strip()))  # starts Ollama, gets the model
        if problem is None:
            threading.Thread(target=brain.warm_up, daemon=True).start()
        else:
            status(f"! {problem}. Right-click the circle > Fix Onyx.")
            speaker.say(phrases.say(problem.code, config.DEFAULT_LANG), config.DEFAULT_LANG)

        voice = False
        if mic is not None and assistant.start_mic():
            try:
                from voice.stt import Transcriber
                from voice.wake import make_detector
                status("Loading speech recognition (the first start downloads it and tests the graphics card: "
                       "a few minutes)…")
                stt = Transcriber()
                stt.load()
                assistant.stt = stt
                assistant.detector = make_detector()
                voice = True
            except Exception as e:
                log.exception("speech model failed to load")
                status(f"! Speech recognition didn't load: {e}. Right-click the circle > Fix Onyx.")
                speaker.say(phrases.say("speech_model_failed", config.DEFAULT_LANG), config.DEFAULT_LANG)
                mic.stop()
        elif mic is not None:
            status("! No microphone found. Right-click the circle > Fix Onyx.")
            speaker.say(phrases.say("no_mic", config.DEFAULT_LANG), config.DEFAULT_LANG)

        threading.Thread(target=assistant.worker_loop, name="worker", daemon=True).start()
        # Reminders: announce any missed while Onyx was off, then keep time.
        from memory import reminders
        from memory.notes import embed_pending
        reminders.scheduler = reminders.Scheduler(assistant.announce)
        reminders.scheduler.start()
        threading.Thread(target=embed_pending, name="embed", daemon=True).start()
        typed = config.TEXT_INPUT and textinput.start(assistant, state)
        state.set_mode("idle")
        if voice:
            engine = "openWakeWord" if assistant.detector else "text match"
            print(f"  Onyx is listening. Say \"Onyx, open Notepad\". (wake word: {engine})")
            threading.Thread(target=_guard(assistant.voice_loop), name="voice", daemon=True).start()
            if problem is None:
                status('Ready. Say "Onyx, open Notepad".')
                if config.SAY_READY:
                    speaker.say(phrases.say("ready", config.DEFAULT_LANG), config.DEFAULT_LANG)

                def clear():
                    if state.status.startswith("Ready"):
                        state.status = ""
                        _refresh_tray()
                threading.Timer(20, clear).start()
        if typed:
            print("  " + textinput.HELP)
        if not voice and not typed:
            log.error("no microphone and no terminal: nothing to listen to")
            print("  ! no microphone and no terminal; exiting")
            state.quit()

    def _guard(fn):
        def run():
            try:
                fn()
            except Exception:
                log.exception("voice loop crashed; typed commands still work")
        return run

    from safety.hotkey import Hotkey
    from safety.killswitch import kill
    hotkey = Hotkey(config.KILL_HOTKEY, lambda: kill.trigger("hotkey"))
    if hotkey.start():
        print(f"  Kill switch: say \"Onyx stop\" or press {config.KILL_HOTKEY.title()}.")
    elif sys.platform == "win32" and config.KILL_HOTKEY:
        print(f"  ! kill-switch hotkey unavailable: {hotkey.failed}. Say \"Onyx stop\" or use the circle's menu.")

    dashboard = None
    if config.DASHBOARD:
        from desktop.dashboard import Controls, Dashboard
        import doctor

        def dash_info() -> dict:
            stt = getattr(assistant, "stt", None)
            speech = (f"whisper {stt.model_name} on {'GPU' if stt.device == 'cuda' else 'CPU'}" if stt
                      else "off (typing only)" if assistant.mic is None else "loading…")
            return {"speech": speech, "pc": hw.describe().split(" -> ")[0]}

        dashboard = Dashboard(Controls(state, submit=lambda t: assistant.submit(t, source="text"),
                                       on_stop=lambda: kill.trigger("dashboard"), on_fix=doctor.open_in_console,
                                       info=dash_info))
        if dashboard.start():
            print(f"  Dashboard: {dashboard.url}  (or tray / circle menu > Dashboard)")
        else:
            dashboard = None

    signal.signal(signal.SIGINT, lambda *_: state.quit())
    threading.Thread(target=startup, name="startup", daemon=True).start()

    orb = None
    if not args.no_orb:
        try:
            from orb import Orb
            orb = Orb(state, on_stop=lambda: kill.trigger("orb"))
        except Exception as e:  # no display / tkinter missing
            log.warning("orb unavailable: %s", e)
            print(f"  (orb unavailable: {e})")

    def open_settings():
        """The settings window lives on the orb's Tk thread."""
        if orb is None:
            log.info("settings window needs the circle (started with --no-orb)")
            return
        from desktop.settings_window import open_window
        orb.root.after(0, lambda: open_window(orb.root))

    import tools.preferences
    tools.preferences.ui_hook = open_settings if orb else None
    if orb:
        orb.on_settings = open_settings
        orb.on_dashboard = dashboard.open if dashboard else None
    from desktop.tray import Tray, TrayActions
    tray = Tray(TrayActions(state, on_stop=lambda: kill.trigger("tray"), on_settings=open_settings,
                            on_quit=state.quit, on_dashboard=dashboard.open if dashboard else None))
    ui["tray"] = tray
    if tray.start():
        print("  Onyx is in the system tray (right-click it for pause, settings, logs, quit).")
    if orb:
        orb.run()
    else:
        state.stop_event.wait()
    hotkey.stop()
    tray.stop()
    if mic:
        mic.stop()
    print("  Bye.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
