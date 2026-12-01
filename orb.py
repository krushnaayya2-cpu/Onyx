"""The glowing circle: a small frameless, always-on-top, transparent window.

idle      slow breathing
listening grows and glows with mic volume
thinking  a ring spins around the core
speaking  ripples move outward with the voice
paused    dim grey

Runs on the main thread and only *reads* state, so it never blocks.
Drag with the left button; right-click for Pause/Resume and Quit.
"""
from __future__ import annotations

import logging
import math
import sys
import time

import config
from state import State

log = logging.getLogger("onyx.orb")

KEY = "#010203"  # this exact colour becomes see-through on Windows
_BG = (8, 18, 26)  # colour the glow fades into


def _mix(c1, c2, t: float) -> str:
    t = max(0.0, min(1.0, t))
    r, g, b = (int(a + (b_ - a) * t) for a, b_ in zip(c1, c2))
    return f"#{r:02x}{g:02x}{b:02x}"


class Orb:
    def __init__(self, state: State, on_quit=None, on_stop=None):
        import tkinter as tk

        self.tk = tk
        self.state = state
        self.on_quit = on_quit
        self.on_stop = on_stop
        self.on_settings = None
        self.on_dashboard = None
        self.size = config.ORB_SIZE
        self.root = tk.Tk()
        self.root.title("Onyx")
        self.root.overrideredirect(True)  # no title bar, no taskbar button
        self.root.attributes("-topmost", True)
        self._transparent = False
        try:
            self.root.attributes("-transparentcolor", KEY)  # Windows only
            self._transparent = True
        except tk.TclError:
            try:
                self.root.attributes("-alpha", 0.92)
            except tk.TclError:
                pass
        self.canvas = tk.Canvas(self.root, width=self.size, height=self.size, bg=KEY,
                                highlightthickness=0, bd=0)
        self.canvas.pack()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        mx, my = config.ORB_MARGIN
        self.root.geometry(f"{self.size}x{self.size}+{sw - self.size - mx}+{sh - self.size - my}")

        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="Pause", command=self.toggle_pause)
        self.menu.add_command(label=f"Stop everything ({config.KILL_HOTKEY.title()})",
                              command=lambda: self.on_stop and self.on_stop())
        self.menu.add_command(label="Dashboard", command=lambda: self.on_dashboard and self.on_dashboard())
        self.menu.add_command(label="Settings…", command=lambda: self.on_settings and self.on_settings())
        self.menu.add_command(label="Fix Onyx…", command=self._fix)
        self.menu.add_separator()
        self.menu.add_command(label="Quit Onyx", command=self.quit)
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<Button-3>", self._popup)
        self.canvas.bind("<Button-2>", self._popup)  # macOS right-click

        # What Onyx is doing ("Loading speech…", "Ready", or a problem), shown beside the circle.
        self._status_shown = None
        self.label_win = tk.Toplevel(self.root)
        self.label_win.overrideredirect(True)
        self.label_win.attributes("-topmost", True)
        self.label = tk.Label(self.label_win, text="", bg="#1b1f2a", fg="#e8ecf4", font=("Segoe UI", 10),
                              padx=10, pady=6, justify="left", wraplength=300)
        self.label.pack()
        self.label.bind("<Button-1>", lambda e: self.label_win.withdraw())  # click to hide
        self.label_win.withdraw()

        self._drag_off = (0, 0)
        self._smooth = 0.0
        self._t0 = time.monotonic()
        self._fps = config.ORB_FPS if isinstance(config.ORB_FPS, int) else 30
        self._fps_idle = config.ORB_FPS_IDLE if isinstance(config.ORB_FPS_IDLE, int) else 12
        self._power_check = 0.0
        self._saving = False

    # --- interaction ----------------------------------------------------------
    def _drag_start(self, e):
        self._drag_off = (e.x, e.y)

    def _drag(self, e):
        x = self.root.winfo_pointerx() - self._drag_off[0]
        y = self.root.winfo_pointery() - self._drag_off[1]
        self.root.geometry(f"+{x}+{y}")

    def _popup(self, e):
        self.menu.entryconfigure(0, label="Resume" if self.state.paused else "Pause")
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

    def _fix(self):
        try:
            import doctor
            doctor.open_in_console()
        except Exception:
            log.exception("couldn't open Fix Onyx")

    def _show_status(self) -> None:
        text = self.state.status
        if text == self._status_shown:
            return
        self._status_shown = text
        if not text:
            self.label_win.withdraw()
            return
        problem = text.startswith("!")
        self.label.configure(text=text.lstrip("! "), fg="#ffb4a8" if problem else "#e8ecf4")
        self.label_win.update_idletasks()
        w, h = self.label_win.winfo_reqwidth(), self.label_win.winfo_reqheight()
        x = self.root.winfo_x() - w - 8
        y = self.root.winfo_y() + (self.size - h) // 2
        self.label_win.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.label_win.deiconify()

    def toggle_pause(self):
        self.state.paused = not self.state.paused
        log.info("paused" if self.state.paused else "resumed")

    def quit(self):
        self.state.quit()
        if self.on_quit:
            self.on_quit()

    # --- drawing --------------------------------------------------------------
    def _glow(self, cx, cy, r, color, intensity):
        """Soft glow: concentric discs from dim/outside to bright/inside."""
        c = self.canvas
        steps = 7
        r = min(r, (self.size / 2 - 2) / (1 + 0.09 * steps))  # never clip at the window edge
        for i in range(steps, 0, -1):
            rr = r * (1 + 0.09 * i)
            c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, outline="",
                          fill=_mix(_BG, color, intensity * (1 - i / (steps + 1)) * 0.55))
        c.create_oval(cx - r, cy - r, cx + r, cy + r, outline="", fill=_mix(_BG, color, 0.55 + 0.45 * intensity))
        ri = r * 0.55
        c.create_oval(cx - ri, cy - ri, cx + ri, cy + ri, outline="", fill=_mix(color, (255, 255, 255), 0.35 * intensity))

    def draw(self, mode: str, level: float, t: float, paused: bool) -> None:
        c = self.canvas
        c.delete("all")
        s = self.size
        cx = cy = s / 2
        base = s * 0.22
        color = config.ORB_COLOR
        # Ease the level so the orb doesn't jitter.
        self._smooth += (level - self._smooth) * 0.35

        if paused:
            self._glow(cx, cy, base * 0.9, (110, 120, 128), 0.35)
            return
        if mode == "listening":
            r = base * (1.0 + 0.45 * self._smooth)
            self._glow(cx, cy, r, color, 0.75 + 0.25 * self._smooth)
        elif mode == "thinking":
            self._glow(cx, cy, base * 0.95, color, 0.7)
            ring = base * 1.45
            start = (t * 300) % 360
            for k, ext in enumerate((70, 40)):
                c.create_arc(cx - ring, cy - ring, cx + ring, cy + ring, start=start + k * 180,
                             extent=ext, style=self.tk.ARC, width=3, outline=_mix(_BG, color, 0.95))
        elif mode == "speaking":
            self._glow(cx, cy, base * (1.0 + 0.2 * self._smooth), color, 0.85)
            for k in range(3):
                phase = (t * 0.9 + k / 3) % 1.0
                rr = base * (1.1 + phase * 1.1)
                fade = (1 - phase) * (0.5 + 0.5 * self._smooth)
                c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, width=2, outline=_mix(_BG, color, fade))
        elif mode == "working":
            # Acting in the browser: three dots orbiting a steady core.
            self._glow(cx, cy, base * 0.9, color, 0.65)
            ring = base * 1.4
            for k in range(3):
                a = t * 2.4 + k * 2 * math.pi / 3
                x, y = cx + ring * math.cos(a), cy + ring * math.sin(a)
                d = base * 0.16
                c.create_oval(x - d, y - d, x + d, y + d, outline="", fill=_mix(_BG, color, 0.95))
        else:  # idle: slow breathing, ~5 s per breath
            b = 0.5 + 0.5 * math.sin(t * 2 * math.pi / 5)
            self._glow(cx, cy, base * (0.92 + 0.06 * b), color, 0.45 + 0.25 * b)

    def _tick(self):
        if not self.state.running:
            self.root.destroy()
            return
        try:
            self.draw(self.state.mode, self.state.level, time.monotonic() - self._t0, self.state.paused)
            self._show_status()
        except Exception:
            log.exception("orb draw failed")
        self.root.after(self._interval(), self._tick)

    def _interval(self) -> int:
        """Slow breathing needs few frames; busy states get smooth motion. On low battery, half."""
        now = time.monotonic()
        if now - self._power_check > 60:
            self._power_check = now
            try:
                from perf.hardware import saving_power
                self._saving = saving_power()
            except Exception:
                self._saving = False
        fps = self._fps_idle if self.state.mode == "idle" or self.state.paused else self._fps
        if self._saving:
            fps = max(5, fps // 2)
        return int(1000 / fps)

    def run(self) -> None:
        self.root.after(0, self._tick)
        self.root.mainloop()


def enable_dpi_awareness() -> None:
    """Crisp orb on scaled Windows displays."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
