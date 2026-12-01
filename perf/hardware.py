"""What kind of PC is this, and what should Onyx use on it?

Detects RAM, physical CPU cores, an NVIDIA GPU and its memory, and the
battery, then fills in every setting left on "auto": Whisper model and
threads, the cheap wake-word check, the brain's context size, the orb's
frame rate, and battery saving.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional

import config

log = logging.getLogger("onyx.perf")
applied: set[str] = set()  # settings this module filled in (so a CPU fallback may change them again)


@dataclass
class Hardware:
    ram_gb: float
    cores: int  # physical cores
    gpu_name: str = ""
    vram_gb: float = 0.0  # NVIDIA GPU memory; 0 = no usable GPU
    on_battery: bool = False
    battery_percent: Optional[int] = None

    @property
    def tier(self) -> str:
        """low: <= 8 GB RAM or <= 2 cores, no GPU. high: a GPU with >= 8 GB. mid: the rest."""
        if self.vram_gb >= 8:
            return "high"
        if self.ram_gb <= 8.5 or self.cores <= 2:
            return "low" if self.vram_gb < 4 else "mid"
        return "mid"

    def describe(self) -> str:
        gpu = f"{self.gpu_name} ({self.vram_gb:.0f} GB)" if self.vram_gb else "no NVIDIA GPU"
        bat = "" if self.battery_percent is None else \
            f", battery {self.battery_percent}%{' (unplugged)' if self.on_battery else ''}"
        return f"{self.ram_gb:.0f} GB RAM, {self.cores} cores, {gpu}{bat} -> '{self.tier}' profile"


_gpu_info = {"name": "", "driver": ""}


def gpu_signature() -> str:
    """GPU name and driver version (to notice a new driver), detected at most once."""
    if not _gpu_info["name"]:
        _nvidia()
    return f"{_gpu_info['name']}|{_gpu_info['driver']}"


def _nvidia() -> tuple[str, float]:
    """Name and memory (GB) of the first NVIDIA GPU, via nvidia-smi (a fixed command)."""
    try:
        from voice.gpu import add_cuda_dll_dirs
        add_cuda_dll_dirs()
        import ctranslate2
        if ctranslate2.get_cuda_device_count() == 0:
            return "", 0.0
    except Exception:
        return "", 0.0
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        name, mem, driver = (x.strip() for x in out.strip().splitlines()[0].rsplit(",", 2))
        _gpu_info.update(name=name, driver=driver)
        return name, float(mem) / 1024
    except Exception:
        return "NVIDIA GPU", 4.0  # CUDA works but nvidia-smi didn't answer: assume a small laptop GPU


def detect() -> Hardware:
    import psutil
    ram = psutil.virtual_memory().total / 1024 ** 3
    cores = psutil.cpu_count(logical=False) or max(1, (os.cpu_count() or 2) // 2)
    name, vram = _nvidia()
    bat = None
    try:
        bat = psutil.sensors_battery()
    except Exception:
        pass
    return Hardware(ram, cores, name, vram, bool(bat and not bat.power_plugged),
                    round(bat.percent) if bat else None)


def plan(hw: Hardware) -> dict:
    """The settings for this PC (only applied where config says "auto")."""
    gpu = hw.vram_gb >= 2
    return {
        # Big Whisper only with plenty of GPU memory. On a 4-6 GB laptop GPU the brain (about 2.5 GB) must
        # fit entirely in the GPU, so Whisper stays small and in 8-bit (about 0.5 GB).
        "WHISPER_MODEL": "large-v3-turbo" if hw.vram_gb >= 8 else "small",
        "WHISPER_COMPUTE": "float16" if hw.vram_gb >= 8 else ("int8_float16" if gpu else "int8"),
        "WHISPER_THREADS": max(2, min(8, hw.cores)),
        # On CPU, check for "Onyx" with the tiny model first; the full model runs only after a hit.
        "WAKE_GATE_MODEL": "" if gpu else "tiny",
        "OLLAMA_NUM_CTX": 8192,
        "ORB_FPS_IDLE": 8 if hw.tier == "low" else 12,
        "ORB_FPS": 20 if hw.tier == "low" else 30,
    }


def apply(hw: Optional[Hardware] = None) -> Hardware:
    hw = hw or detect()
    for key, value in plan(hw).items():
        if getattr(config, key, None) == "auto":
            setattr(config, key, value)
            applied.add(key)
    log.info("hardware: %s", hw.describe())
    return hw


def saving_power(hw: Optional[Hardware] = None) -> bool:
    """Unplugged and below POWER_SAVER_PERCENT: animate less, keep the CPU calmer."""
    if not config.POWER_SAVER:
        return False
    try:
        import psutil
        bat = psutil.sensors_battery()
    except Exception:
        return False
    return bool(bat and not bat.power_plugged and bat.percent <= config.POWER_SAVER_PERCENT)


def advice(hw: Hardware) -> list[str]:
    """Hints printed by `main.py --check`."""
    tips = []
    if hw.ram_gb <= 8.5 and config.OLLAMA_MODEL not in ("qwen2.5:1.5b", "qwen2.5:3b"):
        tips.append(f"{hw.ram_gb:.0f} GB RAM: {config.OLLAMA_MODEL} may be slow; qwen2.5:3b fits better")
    big = config.OLLAMA_MODEL not in ("qwen2.5:1.5b", "qwen2.5:3b")
    if hw.vram_gb >= 7 and not big:
        tips.append(f"{hw.vram_gb:.0f} GB GPU: a smarter brain fits on it: setup.ps1 -Model qwen2.5:7b")
    elif 2 <= hw.vram_gb < 7 and big:
        tips.append(f"{config.OLLAMA_MODEL} doesn't fit in {hw.vram_gb:.0f} GB of GPU memory and runs mostly on "
                    "the CPU; qwen2.5:3b fits entirely and answers several times faster")
    elif hw.vram_gb < 2 and hw.ram_gb >= 15 and not big:
        tips.append(f"{hw.ram_gb:.0f} GB RAM: qwen2.5:7b is smarter but about half as fast on a CPU "
                    "(setup.ps1 -Model qwen2.5:7b)")
    if 2 <= hw.vram_gb < 8:
        tips.append(f"{hw.vram_gb:.0f} GB GPU: the brain gets the GPU, Whisper 'small' runs beside it in 8-bit")
        if sys.platform == "win32" and os.environ.get("OLLAMA_FLASH_ATTENTION") != "1":
            tips.append("run setup.ps1 again (or set OLLAMA_FLASH_ATTENTION=1 and OLLAMA_KV_CACHE_TYPE=q8_0, "
                        "then restart Ollama) so the brain uses less GPU memory")
    if sys.platform == "win32" and hw.on_battery:
        tips.append("on battery: Windows 'Best performance' power mode makes replies faster")
    return tips
