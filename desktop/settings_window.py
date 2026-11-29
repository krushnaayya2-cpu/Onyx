"""A small settings window (tkinter, opened from the tray or the orb's menu)."""
from __future__ import annotations

import logging

import settings
from desktop import autostart

log = logging.getLogger("onyx.settings")

LANGS = [("auto", "Same as I speak"), ("en", "English"), ("hi", "हिंदी (Hindi)"), ("mr", "मराठी (Marathi)")]


def save_form(values: dict) -> list[str]:
    """Apply the form's values; returns the settings that changed."""
    changed = []
    for key in ("reply_language", "voice", "speech_rate", "barge_in", "chime", "ai_monthly_budget_usd",
                "wake_strictness"):
        if key in values and values[key] != settings.get(key):
            settings.set(key, values[key])
            changed.append(key)
    if "autostart" in values and bool(values["autostart"]) != autostart.is_enabled():
        autostart.enable() if values["autostart"] else autostart.disable()
        changed.append("autostart")
    return changed


def open_window(root) -> object:
    """Show the window (call on the Tk main thread)."""
    import tkinter as tk
    from tkinter import ttk

    from desktop.tray import open_folder
    import config

    win = tk.Toplevel(root)
    win.title("Onyx settings")
    win.attributes("-topmost", True)
    win.resizable(False, False)
    pad = {"padx": 10, "pady": 4, "sticky": "w"}
    row = iter(range(100))

    lang = tk.StringVar(value=dict(LANGS)[settings.get("reply_language")])
    voice = tk.StringVar(value=settings.get("voice"))
    rate = tk.IntVar(value=settings.get("speech_rate"))
    barge = tk.BooleanVar(value=settings.get("barge_in"))
    chime = tk.BooleanVar(value=settings.get("chime"))
    budget = tk.DoubleVar(value=settings.get("ai_monthly_budget_usd"))
    strict = tk.IntVar(value=int(round(settings.get("wake_strictness") * 100)))
    auto = tk.BooleanVar(value=autostart.is_enabled())

    r = next(row)
    ttk.Label(win, text="Reply language").grid(row=r, column=0, **pad)
    ttk.Combobox(win, textvariable=lang, values=[n for _, n in LANGS], state="readonly", width=22).grid(
        row=r, column=1, **pad)
    r = next(row)
    ttk.Label(win, text="Voice").grid(row=r, column=0, **pad)
    f = ttk.Frame(win)
    f.grid(row=r, column=1, **pad)
    ttk.Radiobutton(f, text="Female", value="female", variable=voice).pack(side="left")
    ttk.Radiobutton(f, text="Male", value="male", variable=voice).pack(side="left")
    r = next(row)
    ttk.Label(win, text="Speaking speed (%)").grid(row=r, column=0, **pad)
    tk.Scale(win, from_=-50, to=50, orient="horizontal", variable=rate, length=180).grid(row=r, column=1, **pad)
    r = next(row)
    ttk.Label(win, text="Wake word strictness").grid(row=r, column=0, **pad)
    tk.Scale(win, from_=60, to=95, orient="horizontal", variable=strict, length=180).grid(row=r, column=1, **pad)
    r = next(row)
    ttk.Label(win, text="Monthly cloud AI budget ($)").grid(row=r, column=0, **pad)
    ttk.Spinbox(win, from_=0, to=500, increment=1, textvariable=budget, width=8).grid(row=r, column=1, **pad)
    for text, var in [('Stop with "Onyx stop" while it talks', barge), ("Chime before reminders", chime),
                      ("Start with Windows", auto)]:
        ttk.Checkbutton(win, text=text, variable=var).grid(row=next(row), column=0, columnspan=2, **pad)

    def save():
        code = {n: c for c, n in LANGS}[lang.get()]
        changed = save_form({"reply_language": code, "voice": voice.get(), "speech_rate": rate.get(),
                             "barge_in": barge.get(), "chime": chime.get(),
                             "ai_monthly_budget_usd": budget.get(), "wake_strictness": strict.get() / 100,
                             "autostart": auto.get()})
        log.info("settings saved: %s", ", ".join(changed) or "no changes")
        win.destroy()

    r = next(row)
    b = ttk.Frame(win)
    b.grid(row=r, column=0, columnspan=2, pady=10)
    ttk.Button(b, text="Open logs", command=lambda: open_folder(config.LOG_DIR)).pack(side="left", padx=4)
    ttk.Button(b, text="Open data folder", command=lambda: open_folder(config.DATA_DIR)).pack(side="left", padx=4)
    ttk.Button(b, text="Cancel", command=win.destroy).pack(side="left", padx=4)
    ttk.Button(b, text="Save", command=save).pack(side="left", padx=4)
    win.save = save  # for tests
    return win
