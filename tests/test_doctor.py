"""Onyx fixes itself: a GPU that would crash it, Ollama not running, a missing model,
a silent microphone, a wake word heard differently, and saying when it's ready."""
import sys
import time

import numpy as np

import config
import doctor
from voice import gpu, stt


# --- the GPU is tested in another process, so a crash there can't take Onyx down -------------

def test_a_crashing_gpu_test_does_not_crash_onyx(monkeypatch):
    # like a missing cuDNN DLL: a message, then the process dies without a Python exception
    monkeypatch.setattr(gpu, "PROBE", "import os, sys; sys.stderr.write('Could not locate cudnn_ops64_9.dll'); "
                                      "sys.stderr.flush(); os._exit(3)")
    ok, why = gpu._run_probe("small", "float16", timeout=60)
    assert ok is False and "cudnn" in why


def test_a_passing_gpu_test(monkeypatch):
    monkeypatch.setattr(gpu, "PROBE", "print('GPU-OK')")
    assert gpu._run_probe("small", "float16", timeout=60) == (True, "ok")


def _one_cuda_device(monkeypatch):
    import ctranslate2
    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 1)
    monkeypatch.setattr(config, "WHISPER_DEVICE", "auto")
    monkeypatch.setattr(config, "WHISPER_COMPUTE", "auto")
    monkeypatch.setattr(stt, "gpu_note", "")


def test_broken_gpu_means_cpu_and_the_answer_is_remembered(monkeypatch):
    _one_cuda_device(monkeypatch)
    runs = []
    monkeypatch.setattr(gpu, "_run_probe", lambda m, c, t: runs.append(m) or (False, "cudnn_ops64_9.dll not found"))
    assert stt.pick_device() == ("cpu", "int8")
    assert "cudnn" in stt.gpu_note
    assert stt.pick_device() == ("cpu", "int8") and len(runs) == 1  # cached: no second test
    gpu.gpu_works("small", "float16", force=True)
    assert len(runs) == 2  # the doctor tests again


def test_working_gpu_is_used(monkeypatch):
    _one_cuda_device(monkeypatch)
    monkeypatch.setattr(gpu, "_run_probe", lambda m, c, t: (True, "ok"))
    assert stt.pick_device() == ("cuda", "float16") and stt.gpu_note == ""


def test_a_new_driver_or_library_tests_again(monkeypatch):
    _one_cuda_device(monkeypatch)
    runs = []
    monkeypatch.setattr(gpu, "_run_probe", lambda m, c, t: runs.append(1) or (False, "old driver"))
    stt.pick_device()
    from perf import hardware
    monkeypatch.setattr(hardware, "gpu_signature", lambda: "RTX 3050 Ti|999.99")
    monkeypatch.setattr(gpu, "_run_probe", lambda m, c, t: runs.append(1) or (True, "ok"))
    assert stt.pick_device()[0] == "cuda" and len(runs) == 2


def test_cuda_dlls_from_pip_are_found(tmp_path, monkeypatch):
    site = tmp_path / "Lib" / "site-packages"
    for lib in ("cublas", "cudnn"):
        (site / "nvidia" / lib / "bin").mkdir(parents=True)
    monkeypatch.setattr(sys, "path", [str(site)] + sys.path)
    assert [d.parent.name for d in gpu.cuda_dll_dirs()] == ["cublas", "cudnn"]
    gpu.add_cuda_dll_dirs()  # harmless off Windows


# --- Ollama and models ---------------------------------------------------------------------------

def test_ollama_not_running_is_started(monkeypatch):
    started = []
    monkeypatch.setattr(doctor, "ollama_up", lambda url=None: bool(started))
    real_popen = doctor.subprocess.Popen
    monkeypatch.setattr(doctor.subprocess, "Popen", lambda cmd, **kw: started.append(cmd) or real_popen(
        [sys.executable, "-c", "pass"]))
    assert doctor.start_ollama(programs=[["C:/Ollama/ollama app.exe"]], wait=2)
    assert started == [["C:/Ollama/ollama app.exe"]]


def test_no_ollama_installed_is_reported_not_hung(monkeypatch):
    monkeypatch.setattr(doctor, "ollama_up", lambda url=None: False)
    t = time.monotonic()
    assert doctor.start_ollama(programs=[]) is False and time.monotonic() - t < 1


def test_missing_model_is_downloaded_at_startup(ollama):
    from brain import Brain
    ollama.models = []
    lines = []
    assert doctor.ensure_brain(Brain(url=ollama.url), progress=lines.append) is None
    assert ollama.pulled == [config.OLLAMA_MODEL]
    assert any("downloading" in m for m in lines)


def test_ollama_down_and_unstartable_is_the_error_left(monkeypatch):
    from brain import Brain
    monkeypatch.setattr(doctor, "start_ollama", lambda url=None, **_: False)
    err = doctor.ensure_brain(Brain(url="http://127.0.0.1:9"), progress=lambda m: None)
    assert err is not None and err.code == "ollama_down"


# --- microphone and wake word --------------------------------------------------------------------

def _speech(seconds):
    t = np.arange(int(seconds * config.SAMPLE_RATE)) / config.SAMPLE_RATE
    return (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def test_silent_default_mic_switches_to_one_that_hears(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.setattr(config, "MIC_DEVICE", None)
    monkeypatch.delenv("ONYX_MIC_DEVICE", raising=False)
    rec = lambda device, seconds: _speech(seconds) if device == 3 else np.zeros(int(seconds * 16000), np.float32)
    rep = doctor.Report(lambda m: None)
    audio = doctor.check_mic(rep, lambda m: None, record=rec,
                             devices=lambda: [(1, "Stereo Mix"), (3, "Microphone Array (Realtek)")])
    assert audio is not None and loud(audio)
    assert config.MIC_DEVICE == 3 and "ONYX_MIC_DEVICE=3" in (tmp_path / ".env").read_text()
    assert any("Realtek" in ln for ln in rep.lines)
    monkeypatch.delenv("ONYX_MIC_DEVICE", raising=False)


def loud(a):
    return doctor.loud_enough(a)


def test_no_mic_hears_anything_says_how_to_fix(monkeypatch):
    monkeypatch.setattr(config, "MIC_DEVICE", None)
    rep = doctor.Report(lambda m: None)
    silent = lambda device, seconds: np.zeros(int(seconds * 16000), np.float32)
    assert doctor.check_mic(rep, lambda m: None, record=silent, devices=lambda: [(1, "Mic")]) is None
    assert rep.failed == 1 and "Privacy" in rep.lines[-1]


class _Heard:
    def __init__(self, text):
        self.text = text

    def transcribe(self, audio):
        return stt.Transcript(self.text, "en", 0.9, 0.4)


def test_wake_word_heard_your_way_is_added(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.setattr(config, "WAKE_WORDS", list(config.WAKE_WORDS))
    from voice import wake
    monkeypatch.setattr(wake, "_VARIANTS", list(wake._VARIANTS))
    monkeypatch.delenv("ONYX_EXTRA_WAKE_WORDS", raising=False)
    from voice.wake import match_wake
    assert not match_wake("Aunix, open Notepad").matched
    rep = doctor.Report(lambda m: None)
    doctor.check_wake(rep, _speech(1), _Heard("Aunix, open Notepad"), confirm=lambda q: True)
    assert match_wake("Aunix, open Notepad").matched
    assert "ONYX_EXTRA_WAKE_WORDS=aunix" in (tmp_path / ".env").read_text()
    monkeypatch.delenv("ONYX_EXTRA_WAKE_WORDS", raising=False)


def test_wake_word_already_fine(monkeypatch):
    rep = doctor.Report(lambda m: None)
    doctor.check_wake(rep, _speech(1), _Heard("Onyx, open Notepad"), confirm=lambda q: False)
    assert rep.failed == 0 and 'command: "open Notepad"' in rep.lines[-1]


def test_env_values_are_replaced_not_duplicated(tmp_path):
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=x\nONYX_MIC_DEVICE=1\n")
    doctor.set_env_value("ONYX_MIC_DEVICE", "4", env)
    assert env.read_text().splitlines() == ["ANTHROPIC_API_KEY=x", "ONYX_MIC_DEVICE=4"]
    import os
    os.environ.pop("ONYX_MIC_DEVICE", None)


def test_report_file(tmp_data):
    rep = doctor.Report(lambda m: None)
    rep.ok("Ollama is running")
    rep.fail("no microphone hears anything", "allow desktop apps")
    text = rep.save().read_text(encoding="utf-8")
    assert "[ok] Ollama is running" in text and "-> allow desktop apps" in text and "1 problem" in text
