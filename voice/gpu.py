"""Can Whisper really run on this NVIDIA GPU?

faster-whisper (CTranslate2) needs the cuBLAS 12 and cuDNN 9 DLLs. When cuBLAS is missing
it raises an error, but a missing cuDNN DLL *kills the whole process*, so no try/except
can catch it. So the GPU is tried once in a separate process, and the answer is remembered
until something changes (driver, CTranslate2 version, model). If the test fails, Onyx uses
the CPU, which works everywhere.

setup.ps1 installs the DLLs as pip packages (nvidia-cublas-cu12, nvidia-cudnn-cu12) when it
finds an NVIDIA GPU; add_cuda_dll_dirs() makes Windows find them.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

import config

log = logging.getLogger("onyx.gpu")
_dirs_added = False

PROBE = """
import sys
sys.path.insert(0, {root!r})
from voice.gpu import add_cuda_dll_dirs
add_cuda_dll_dirs()
import numpy as np
from faster_whisper import WhisperModel
m = WhisperModel({model!r}, device="cuda", compute_type={compute!r})
segs, _ = m.transcribe(np.zeros(8000, dtype=np.float32), language="en", beam_size=1)
list(segs)
print("GPU-OK")
"""


def cuda_dll_dirs() -> list[Path]:
    """bin folders of the nvidia-* pip packages (cuBLAS, cuDNN, ...), if installed."""
    found = []
    for base in {Path(p) for p in sys.path if p and "site-packages" in p}:
        nv = base / "nvidia"
        if nv.is_dir():
            found += sorted(d for d in nv.glob("*/bin") if d.is_dir())
    return found


def add_cuda_dll_dirs() -> list[Path]:
    """Let Windows load the CUDA DLLs that came as pip packages. Harmless elsewhere."""
    global _dirs_added
    dirs = cuda_dll_dirs()
    if sys.platform != "win32" or not dirs:
        return dirs
    if not _dirs_added:
        for d in dirs:
            try:
                os.add_dll_directory(str(d))
            except (OSError, AttributeError):
                pass
        os.environ["PATH"] = os.pathsep.join([str(d) for d in dirs] + [os.environ.get("PATH", "")])
        _dirs_added = True
    return dirs


def _cache_path() -> Path:
    return Path(config.DATA_DIR) / "gpu_check.json"


def _key(model: str, compute: str) -> str:
    try:
        import ctranslate2
        ct2 = ctranslate2.__version__
    except Exception:
        ct2 = "?"
    from perf import hardware
    gpu = hardware.gpu_signature()
    dlls = ",".join(p.parent.name for p in cuda_dll_dirs())
    return f"{ct2}|{gpu}|{model}|{compute}|{dlls}"


def _run_probe(model: str, compute: str, timeout: float):
    """(ok, detail). Runs a fixed script with this Python: no user text is involved."""
    root = str(Path(__file__).resolve().parent.parent)
    code = PROBE.format(root=root, model=model, compute=compute)
    try:
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return False, f"the GPU test took more than {timeout:.0f} s"
    except OSError as e:
        return False, str(e)
    if r.returncode == 0 and "GPU-OK" in r.stdout:
        return True, "ok"
    tail = (r.stderr or r.stdout or "").strip().splitlines()[-3:]
    return False, " / ".join(tail) or f"exit code {r.returncode}"


def gpu_works(model: str, compute: str, force: bool = False, timeout: float = 600) -> tuple[bool, str]:
    """Whether Whisper `model` loads and runs on the GPU. Cached; `force` tests again.

    (The first test may download the model, hence the long timeout.)"""
    key = _key(model, compute)
    path = _cache_path()
    if not force:
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved.get("key") == key:
                return bool(saved["ok"]), saved.get("detail", "")
        except (OSError, ValueError, KeyError):
            pass
    t = time.monotonic()
    ok, detail = _run_probe(model, compute, timeout)
    log.info("GPU test for whisper %s/%s: %s (%.0fs)", model, compute, "works" if ok else detail,
             time.monotonic() - t)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"key": key, "ok": ok, "detail": detail, "when": time.time()}), encoding="utf-8")
    except OSError:
        pass
    return ok, detail
