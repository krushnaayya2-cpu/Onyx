"""Onyx doctor: finds what's wrong and fixes what it can.

Run it with `Onyx.cmd --doctor` or the "Fix Onyx" shortcut. It checks, in order:
Ollama (starts it if it isn't running), the brain and memory models (downloads
them if missing), the GPU for speech (tested safely in a separate process), the
microphone (finds one that actually hears you), the wake word (adds the way
Whisper hears *your* "Onyx"), and the voice. Everything is written to
data/logs/doctor.txt, which opens in Notepad at the end.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import requests

import config

log = logging.getLogger("onyx.doctor")
Printer = Callable[[str], None]


class Report:
    def __init__(self, printer: Printer = print):
        self.lines: list[str] = []
        self.failed = 0
        self.printer = printer

    def _add(self, tag: str, msg: str) -> None:
        line = f"[{tag}] {msg}"
        self.lines.append(line)
        self.printer(line)

    def ok(self, msg: str) -> None:
        self._add("ok", msg)

    def fixed(self, msg: str) -> None:
        self._add("fixed", msg)

    def info(self, msg: str) -> None:
        self._add("info", msg)

    def fail(self, msg: str, fix: str = "") -> None:
        self.failed += 1
        self._add("FAIL", msg + (f"\n       -> {fix}" if fix else ""))

    def save(self) -> Path:
        path = Path(config.LOG_DIR) / "doctor.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        head = f"Onyx doctor, {time.strftime('%Y-%m-%d %H:%M')}\n" + "=" * 40 + "\n"
        tail = "\nAll good." if not self.failed else f"\n{self.failed} problem(s) left; see the -> lines."
        path.write_text(head + "\n".join(self.lines) + tail + "\n", encoding="utf-8")
        return path


# --- Ollama ------------------------------------------------------------------------------------

def ollama_up(url: Optional[str] = None) -> bool:
    try:
        return requests.get(f"{url or config.OLLAMA_URL}/api/tags", timeout=2).ok
    except requests.RequestException:
        return False


def ollama_programs() -> list[list[str]]:
    """Ways to start Ollama on this PC, best first (fixed program paths, no user text)."""
    out = []
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        app = Path(local) / "Programs" / "Ollama" / "ollama app.exe"
        if app.exists():
            out.append([str(app)])
    exe = shutil.which("ollama") or (str(Path(local) / "Programs" / "Ollama" / "ollama.exe") if local else "")
    if exe and Path(exe).exists():
        out.append([exe, "serve"])
    return out


def start_ollama(url: Optional[str] = None, wait: float = 30.0, programs=None) -> bool:
    """Start Ollama if it isn't running, and wait until it answers."""
    if ollama_up(url):
        return True
    for cmd in (programs if programs is not None else ollama_programs()):
        try:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                             | getattr(subprocess, "DETACHED_PROCESS", 0))
        except OSError as e:
            log.warning("couldn't start %s: %s", cmd[0], e)
            continue
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if ollama_up(url):
                log.info("started Ollama (%s)", Path(cmd[0]).name)
                return True
            time.sleep(0.5)
    return False


def installed_models(url: Optional[str] = None) -> set[str]:
    try:
        r = requests.get(f"{url or config.OLLAMA_URL}/api/tags", timeout=3)
        names = {m.get("name", "") for m in r.json().get("models", [])}
    except (requests.RequestException, ValueError):
        return set()
    return names | {n[:-7] for n in names if n.endswith(":latest")}


def pull_model(name: str, url: Optional[str] = None, progress: Printer = print) -> bool:
    """Download a model through Ollama's own API, showing progress now and then."""
    try:
        with requests.post(f"{url or config.OLLAMA_URL}/api/pull", json={"model": name, "stream": True},
                           stream=True, timeout=(5, 600)) as r:
            r.raise_for_status()
            last = 0.0
            import json
            for line in r.iter_lines():
                if not line:
                    continue
                msg = json.loads(line)
                if msg.get("error"):
                    progress(f"  {name}: {msg['error']}")
                    return False
                if msg.get("total") and time.monotonic() - last > 5:
                    last = time.monotonic()
                    progress(f"  downloading {name}: {100 * msg.get('completed', 0) / msg['total']:.0f}%")
                if msg.get("status") == "success":
                    return True
    except (requests.RequestException, ValueError) as e:
        progress(f"  {name}: {e}")
        return False
    return name in installed_models(url)


def ensure_brain(brain=None, progress: Printer = print):
    """Make the brain usable: start Ollama, download the model. Returns None or the BrainError left."""
    from brain import Brain, BrainError
    brain = brain or Brain()
    for _ in range(2):
        try:
            brain.check()
            return None
        except BrainError as e:
            err = e
            if e.code == "ollama_down":
                progress("  Ollama isn't running; starting it...")
                if not start_ollama(brain.url):
                    return e
            elif e.code == "no_model":
                progress(f"  downloading the brain ({brain.model}, about 2 GB, once)...")
                if not pull_model(brain.model, brain.url, progress):
                    return e
            else:
                return e
    return err


# --- .env --------------------------------------------------------------------------------------

def set_env_value(key: str, value: str, path: Optional[Path] = None) -> Path:
    """Set KEY=value in .env (replacing an old line), so it holds after a restart."""
    path = path or (config.BASE_DIR / ".env")
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    lines = [ln for ln in lines if ln.split("=", 1)[0].strip() != key] + [f"{key}={value}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ[key] = value
    return path


# --- Microphone and wake word ------------------------------------------------------------------

def _record(device, seconds: float) -> np.ndarray:
    import sounddevice as sd
    audio = sd.rec(int(seconds * config.SAMPLE_RATE), samplerate=config.SAMPLE_RATE, channels=1,
                   dtype="float32", device=device)
    sd.wait()
    return audio[:, 0]


def input_devices() -> list[tuple[int, str]]:
    try:
        import sounddevice as sd
        devs = sd.query_devices()
    except Exception:
        return []
    seen, out = set(), []
    for i, d in enumerate(devs):
        name = d.get("name", "")
        if d.get("max_input_channels", 0) > 0 and name not in seen and "mapper" not in name.lower():
            seen.add(name)
            out.append((i, name))
    return out


def loud_enough(audio: np.ndarray) -> bool:
    return audio.size > 0 and float(np.sqrt(np.mean(audio ** 2))) > 0.003 and float(np.max(np.abs(audio))) > 0.02


def check_mic(report: Report, ask: Printer = print, record=_record, devices=input_devices):
    """Record you saying the wake phrase; if the default mic hears nothing, try the others."""
    ask('\n  >>> Say "Onyx, open Notepad" now (recording 4 seconds)...')
    try:
        audio = record(config.MIC_DEVICE, 4.0)
    except Exception as e:
        report.fail(f"microphone can't be opened: {e}",
                    "Windows Settings > Privacy & security > Microphone: turn on 'Let desktop apps access "
                    "your microphone'. Check that a mic is plugged in.")
        return None
    if loud_enough(audio):
        report.ok(f"microphone hears you (level {float(np.max(np.abs(audio))):.2f})")
        return audio
    others = [(i, n) for i, n in devices() if i != config.MIC_DEVICE][:6]
    if others:
        ask("  The default microphone heard nothing. Keep talking (count 1, 2, 3...) while I try the others.")
    best = None
    for i, name in others:
        try:
            a = record(i, 2.0)
        except Exception:
            continue
        level = float(np.sqrt(np.mean(a ** 2))) if a.size else 0.0
        if loud_enough(a) and (best is None or level > best[0]):
            best = (level, i, name)
    if best:
        set_env_value("ONYX_MIC_DEVICE", str(best[1]))
        config.MIC_DEVICE = best[1]
        report.fixed(f"the default microphone was silent; now using '{best[2]}' (saved in .env)")
        ask('  >>> Say "Onyx, open Notepad" once more...')
        try:
            return record(best[1], 4.0)
        except Exception:
            return None
    report.fail("no microphone hears anything",
                "Windows Settings > Privacy & security > Microphone: allow desktop apps. "
                "Sound settings > Input: pick your mic and check the level moves; unmute it (F-key on laptops).")
    return None


def check_wake(report: Report, audio, transcriber, confirm: Callable[[str], bool]) -> None:
    from voice.wake import match_wake, tokens
    t = transcriber.transcribe(audio)
    heard = t.text.strip()
    if not heard:
        report.fail("Whisper heard no words", "speak a little louder or closer to the mic, then run Fix Onyx again")
        return
    report.info(f'heard: "{heard}" ({t.lang}, {t.seconds:.1f} s)')
    m = match_wake(heard)
    if m.matched:
        report.ok(f'wake word recognised; command: "{m.command}"')
        return
    first = next((w for w in tokens(heard) if len(w) >= 3), "")
    if first and confirm(f'  Onyx heard your "Onyx" as "{first}". Accept "{first}" as the wake word? [y/n] '):
        extra = [w for w in os.environ.get("ONYX_EXTRA_WAKE_WORDS", "").split(",") if w.strip()]
        set_env_value("ONYX_EXTRA_WAKE_WORDS", ",".join(dict.fromkeys(extra + [first.lower()])))
        from voice.wake import add_wake_word
        add_wake_word(first)
        report.fixed(f'"{first}" now wakes Onyx too (saved in .env)')
    else:
        report.fail("the wake word wasn't recognised", 'say "Onyx" clearly at the start; or say yes when asked to '
                    "accept the way it hears you")


def open_in_console() -> bool:
    """Start the doctor in its own console window (from the circle's or the tray's menu)."""
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":  # the shortcut runs without a console; the doctor needs one
        python = python.with_name("python.exe")
    try:
        subprocess.Popen([str(python), str(config.BASE_DIR / "main.py"), "--doctor"], cwd=str(config.BASE_DIR),
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        return True
    except OSError as e:
        log.warning("couldn't start the doctor: %s", e)
        return False


# --- The whole check-up ------------------------------------------------------------------------

def run(printer: Printer = print, confirm: Optional[Callable[[str], bool]] = None, open_report: bool = True) -> int:
    confirm = confirm or (lambda q: input(q).strip().lower() in ("y", "yes", "haan", "ha", "ho", "होय", "हाँ"))
    rep = Report(printer)
    printer("Onyx doctor: checking everything and fixing what I can.\n")
    from perf import hardware
    hw = hardware.apply()
    rep.info(f"this PC: {hw.describe()}")

    # 1. Ollama and the models
    if ollama_up():
        rep.ok("Ollama is running")
    elif start_ollama():
        rep.fixed("Ollama wasn't running; started it")
    else:
        rep.fail("Ollama isn't running and couldn't be started",
                 "install it from ollama.com (or run setup.ps1 again), then open Ollama from the Start Menu")
    if ollama_up():
        have = installed_models()
        for name in (config.OLLAMA_MODEL, config.EMBED_MODEL):
            if name in have:
                rep.ok(f"model {name} installed")
            elif pull_model(name, progress=printer):
                rep.fixed(f"model {name} was missing; downloaded it")
            else:
                rep.fail(f"model {name} is missing", f"check the internet connection, then: ollama pull {name}")
        from brain import Brain
        t = time.monotonic()
        try:
            reply = list(Brain().think("Say OK.", "en"))
            rep.ok(f"the brain answers ({time.monotonic() - t:.1f} s)")
            log.info("doctor brain reply: %s", reply)
        except Exception as e:
            rep.fail(f"the brain didn't answer: {e}", "restart Ollama from the tray, then run Fix Onyx again")

    # 2. Speech on the GPU or CPU (the GPU is tested in a separate process: it can't crash this one)
    from voice import stt
    stt.gpu_note = ""
    if hw.vram_gb:
        from voice.gpu import gpu_works
        name = stt.model_name("cuda")
        compute = config.WHISPER_COMPUTE if config.WHISPER_COMPUTE != "auto" else "float16"
        printer("  testing speech on the GPU (the first time can take a few minutes)...")
        ok, why = gpu_works(name, compute, force=True)
        if ok:
            rep.ok(f"speech runs on the GPU ({hw.gpu_name})")
        else:
            rep.info(f"speech can't use the GPU, so it runs on the CPU (fine, a bit slower). Reason: {why[:200]}")
            if sys.platform == "win32":
                rep.info("to use the GPU: run setup.ps1 again (it installs the CUDA libraries), then Fix Onyx")
    transcriber = None
    try:
        printer("  loading the speech model (the first time downloads it)...")
        transcriber = stt.Transcriber()
        transcriber.load()
        rep.ok(f"speech model {transcriber.model_name} on {transcriber.device}")
    except Exception as e:
        rep.fail(f"the speech model didn't load: {e}", "check the internet connection (first download), "
                 "then run Fix Onyx again")

    # 3. Microphone and wake word
    audio = check_mic(rep, printer)
    if audio is not None and transcriber is not None:
        check_wake(rep, audio, transcriber, confirm)

    # 4. Voice
    try:
        from voice.tts import EdgeSynth
        pcm, sr = EdgeSynth().synthesize("Onyx check.", "en")
        rep.ok("online voice works")
    except Exception as e:
        rep.info(f"online voice unavailable ({e}); the offline voice is used instead")

    path = rep.save()
    printer(f"\nReport saved: {path}")
    printer("All good: start Onyx and say \"Onyx, open Notepad\"." if not rep.failed
            else f"{rep.failed} problem(s) left: see the -> lines above.")
    if open_report and sys.platform == "win32":
        try:
            os.startfile(str(path))  # opens in Notepad
        except OSError:
            pass
    return 0 if not rep.failed else 1
