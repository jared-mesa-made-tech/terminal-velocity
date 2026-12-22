"""Terminal Velocity on Windows.

One small program: a tray icon, Control+Space to start or stop talking, a bubble that says what is going on, and a setup
window. It runs three helpers and restarts them when they end: the brain (safety gate, screen, `serve`), the live Claude
session (`talk`), and the Rust client that sees the screen and uses the mouse and keyboard. The client starts only after
the user said yes to that here.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import queue
import secrets
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from ..audio import local_speech
from ..audio.vad import rms_dbfs
from ..talk import find_claude
from . import system
from .cursor import Comet, picture

# Quieter than any real room for 8 s of 40 ms chunks, with no sound before it: a muted microphone. Some headsets send
# pure silence between words, so once anything was heard the microphone is known to work.
DEAD_DB, DEAD_CHUNKS = -80.0, 200
SETTINGS = system.HOME / "windows.json"
LOGS = system.HOME / "logs"
BRAIN, TALK = 8865, 8870
MODEL = "claude-haiku-5-5"
OPENED, CHOSEN = 21, 22  # WM_USER + these: the app was started again while it runs; another shortcut was chosen
# Tried in order, because another program may own the first: name, MOD_CONTROL (2) | MOD_SHIFT (4), VK_SPACE
SHORTCUTS = [("Ctrl+Space", 2, 0x20), ("Ctrl+Shift+Space", 2 | 4, 0x20)]
SPEECH = "parakeet:v3"
INK, INK2, PAPER, CARD, CLAY, OK = "#FAF9F5", "#C2C0B6", "#262624", "#30302E", "#D97757", "#4FD39A"
AGREE = (
    "While it works on a request, Terminal Velocity sends your screen to Anthropic through Claude Code, and uses your real "
    "mouse and keyboard. Your voice stays on this PC. Move the mouse to take over; press Esc twice to stop."
)


def settings() -> dict:
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(**changes) -> None:
    system.HOME.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps({**settings(), **changes}, indent=2), encoding="utf-8")


def client_path() -> Path | None:
    """The Windows client: named in the environment, installed next to the app, or built in this checkout."""
    name = "terminal-velocity-windows.exe"
    root = Path(__file__).resolve().parents[3]
    given = os.environ.get("TERMINAL_VELOCITY_CLIENT")
    for p in [*([Path(given)] if given else []), root / "bin" / name, root / "clients/target/release" / name]:
        if p.is_file():
            return p
    return None


def signed_in() -> bool | None:
    """Claude Code's own answer; None when it is not installed. Its sign-in files are never opened."""
    claude = find_claude()
    if not claude:
        return None
    try:
        done = subprocess.run(
            [claude, "auth", "status"], capture_output=True, timeout=20, creationflags=system.NO_WINDOW
        )
        return bool(json.loads(done.stdout or b"{}").get("loggedIn"))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def post(op: str, text: str = "") -> bool:
    try:
        token = (system.HOME / "talk-token").read_text().strip()
        req = urllib.request.Request(
            f"http://127.0.0.1:{TALK}/{op}",
            data=json.dumps({"text": text}).encode(),
            headers={"Content-Type": "application/json", "X-Talk-Token": token},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            r.read()
        return True
    except OSError:
        return False


class Helpers:
    """The brain, the Claude session and the client, kept running. `say` gets what the client wants shown."""

    def __init__(self, say):
        self.say = say
        self.children = system.Children()
        self.token = secrets.token_hex(32)
        self.quitting = False
        self.running: dict[str, subprocess.Popen] = {}
        self.wanted: set[str] = set()

    def env(self, **more: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("TERMINAL_VELOCITY_")}
        return {**env, "PYTHONUTF8": "1", **more}

    def start(self, name: str) -> None:
        if name not in self.wanted:
            self.wanted.add(name)
            threading.Thread(target=self._keep, args=(name,), daemon=True, name=name).start()

    def _command(self, name: str) -> tuple[list[str], dict[str, str]] | None:
        me = [system.python(), "-m", "terminal_velocity.cli"]
        url = f"ws://127.0.0.1:{BRAIN}/v1/session"
        if name == "brain":
            args = ["serve", "--host", "127.0.0.1", "--port", str(BRAIN), "--app-provider", f"claude-code:{MODEL}"]
            return me + args + ["--stt", "off", "--decider", "local"], self.env(
                TERMINAL_VELOCITY_OWNER_TOKEN=self.token
            )
        if name == "talk":
            return me + ["talk", "--model", MODEL, "--exit-with-parent"], self.env()
        client = client_path()
        if client is None:
            return None
        args = ["--brain", url, "--stay", "--yes", "--mode", "drive", "--allow-drive"]
        return [str(client), *args], self.env(
            TERMINAL_VELOCITY_OWNER_TOKEN=self.token, TERMINAL_VELOCITY_OWNER_BRAIN=url
        )

    def _keep(self, name: str) -> None:
        LOGS.mkdir(parents=True, exist_ok=True)
        wait = 1.0
        while not self.quitting:
            made = self._command(name)
            if made is None:
                self.say("problem", "The Windows helper is missing. Install Terminal Velocity again.")
                return
            began = time.monotonic()
            log = LOGS / f"{name}.log"
            if log.is_file() and log.stat().st_size > 2_000_000:
                log.replace(log.with_suffix(".old.log"))
            p = self.running[name] = self.children.start(*made, log=None if name == "client" else log)
            if name == "client":
                self._read_client(p, log)
            p.wait()
            wait = 1.0 if time.monotonic() - began > 20 else min(wait * 2, 30.0)
            if not self.quitting:
                time.sleep(wait)

    def _read_client(self, p: subprocess.Popen, log: Path) -> None:
        with open(log, "ab") as out:
            for raw in p.stdout:
                line = raw.decode("utf-8", "replace").strip()
                kind, _, rest = line.partition(": ")
                if line == "ready":
                    self.say("ready", "")
                elif line == "stopped":
                    self.say("stopped", "")
                elif kind == "label":
                    self.say("working" if rest == "Working" else "resting", "")
                elif kind == "say":  # what Claude said: shown, never logged
                    self.say("say", rest)
                    continue
                out.write((line + "\n").encode())
                out.flush()

    def quit(self) -> None:
        self.quitting = True
        for p in self.running.values():
            if p.poll() is None:
                p.terminate()


class Listening:
    """Microphone to text to Claude, on its own event loop."""

    def __init__(self, say):
        self.say = say
        self.on = False
        self.dead, self.alive = 0, False
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self._run, daemon=True, name="voice").start()
        self.voice = None
        self.level = 0.0
        self.mic = system.Microphone(lambda c: self.loop.call_soon_threadsafe(self._chunk, c), self._failed)

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def _make(self):
        from ..audio.stt import make_stt
        from ..config import Config
        from .voice import Voice

        cfg = Config()
        cfg.stt = SPEECH

        async def send(text: str) -> None:
            self.say("heard", text)
            if not await asyncio.to_thread(post, "say", text):
                self.say("problem", "Claude is not ready yet. Try again in a moment.")

        async def stop() -> None:
            await asyncio.to_thread(post, "stop")
            self.say("stopped", "")

        return Voice(make_stt(cfg.stt, cfg), send, stop)

    def _chunk(self, chunk: bytes) -> None:
        if self.on and self.voice is not None:
            loud = rms_dbfs(chunk)
            self.level = min(1.0, max(0.0, (loud + 55) / 40))  # for the bars: a quiet room 0, a clear voice 1
            if loud >= DEAD_DB:
                self.alive = True
            self.dead += 1
            if self.dead == DEAD_CHUNKS and not self.alive:
                self.say("problem", "Your microphone is silent. Unmute it on the headset, or pick another in Windows.")
            self.voice.feed(chunk)

    def _failed(self, why: str) -> None:
        self.on = False
        self.say("problem", why)

    def toggle(self) -> None:
        if self.on:
            self.on = False
            self.mic.stop()
            self.loop.call_soon_threadsafe(self._end)
            self.say("idle", "")
            return
        if not local_speech.installed(SPEECH):
            self.say("setup", "")
            return
        if self.voice is None:
            self.voice = self._make()
        self.on, self.dead, self.alive = True, 0, False
        self.mic.start()
        self.say("listening", "")

    def _end(self) -> None:
        if self.voice is not None and self.voice.spoke:
            self.voice.finish()
        elif self.voice is not None:
            self.voice.reset()

    def warm(self) -> None:
        threading.Thread(target=local_speech.preload, args=(SPEECH,), daemon=True).start()


class Tray(threading.Thread):
    """The tray icon and the Control+Space shortcut: both need a window's message loop."""

    def __init__(self, act):
        super().__init__(daemon=True, name="tray")
        self.act = act
        self.hwnd = None
        self.add = None

    def run(self) -> None:
        import win32api
        import win32con
        import win32gui

        gui, con = win32gui, win32con
        message, opened, taskbar = con.WM_USER + 20, con.WM_USER + OPENED, gui.RegisterWindowMessage("TaskbarCreated")

        def menu() -> None:
            m = gui.CreatePopupMenu()
            for i, (word, _) in enumerate(self.items, 1):
                gui.AppendMenu(m, con.MF_STRING if word else con.MF_SEPARATOR, i, word)
            gui.SetForegroundWindow(self.hwnd)
            x, y = gui.GetCursorPos()
            chosen = gui.TrackPopupMenu(m, con.TPM_RETURNCMD | con.TPM_NONOTIFY, x, y, 0, self.hwnd, None)
            if chosen:
                self.act(self.items[chosen - 1][1])

        def proc(hwnd, msg, wparam, lparam):
            if msg == con.WM_HOTKEY:
                self.act("talk")
            elif msg == message and lparam in (con.WM_LBUTTONUP, con.WM_RBUTTONUP):
                menu() if lparam == con.WM_RBUTTONUP else self.act("talk")
            elif msg == opened:
                self.act("opened")
            elif msg == con.WM_USER + CHOSEN:
                self.take_shortcut()
            elif msg == taskbar and self.add:
                try:
                    self.add()
                except gui.error:
                    pass
            elif msg == con.WM_DESTROY:
                try:
                    gui.Shell_NotifyIcon(gui.NIM_DELETE, (hwnd, 0))
                except gui.error:
                    pass
                gui.PostQuitMessage(0)
            else:
                return gui.DefWindowProc(hwnd, msg, wparam, lparam)
            return 0

        self.items = [("Start or stop talking\tCtrl+Space", "talk"), ("Settings", "setup"), ("", ""), ("Quit", "quit")]
        wc = gui.WNDCLASS()
        wc.lpszClassName = "TerminalVelocityTray"
        wc.lpfnWndProc = proc
        wc.hInstance = win32api.GetModuleHandle(None)
        gui.RegisterClass(wc)
        self.hwnd = gui.CreateWindow(wc.lpszClassName, "Terminal Velocity", 0, 0, 0, 0, 0, 0, 0, wc.hInstance, None)
        icon = Path(__file__).with_name("icon.ico")
        image = gui.LoadImage(0, str(icon), con.IMAGE_ICON, 0, 0, con.LR_LOADFROMFILE | con.LR_DEFAULTSIZE)
        data = (
            self.hwnd,
            0,
            gui.NIF_ICON | gui.NIF_MESSAGE | gui.NIF_TIP,
            message,
            image,
            "Terminal Velocity",
        )
        self.add = lambda: gui.Shell_NotifyIcon(gui.NIM_ADD, data)
        try:
            self.add()
        except gui.error:  # no taskbar yet (just signed in): it comes with TaskbarCreated, and the shortcut works
            pass
        self.take_shortcut()
        gui.PumpMessages()

    def take_shortcut(self) -> None:
        """The chosen shortcut, or the next one that no other program owns. On this thread only: Windows ties it here."""
        import ctypes

        user, window = ctypes.windll.user32, ctypes.c_void_p(self.hwnd)
        user.UnregisterHotKey(window, 1)
        for name, held, key in sorted(SHORTCUTS, key=lambda s: s[0] != settings().get("shortcut", SHORTCUTS[0][0])):
            if user.RegisterHotKey(window, 1, held | 0x4000, key):  # MOD_NOREPEAT
                self.items[0] = (f"Start or stop talking\t{name}", "talk")
                self.act(f"shortcut {name}")
                return
        self.act("shortcut-taken")

    def choose(self, name: str) -> None:
        import win32con
        import win32gui

        save(shortcut=name)
        if self.hwnd:
            win32gui.PostMessage(self.hwnd, win32con.WM_USER + CHOSEN, 0, 0)

    def close(self) -> None:
        if self.hwnd:
            import win32con
            import win32gui

            win32gui.PostMessage(self.hwnd, win32con.WM_CLOSE, 0, 0)


class App:
    def __init__(self) -> None:
        import tkinter as tk

        self.tk = tk
        self.events: queue.Queue[tuple[str, str]] = queue.Queue()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("Terminal Velocity")
        self.root.config(bg=PAPER, padx=28, pady=22)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.root.iconify)  # it keeps running; Quit is in the window
        self.root.iconbitmap(str(Path(__file__).with_name("icon.ico")))
        self.helpers = Helpers(self.say)
        self.listening = Listening(self.say)
        self.tray = Tray(lambda what: self.say("menu", what))
        self.welcomed = self.setting_up = False
        self.talk_button = None
        self.shortcut = SHORTCUTS[0][0]
        self.facts: dict[str, object] = {
            "claude": "checking",
            "speech": local_speech.installed(SPEECH),
            "progress": None,
        }
        self.comet = Comet()
        self._bubble()

    def say(self, kind: str, text: str) -> None:
        self.events.put((kind, text))

    # --- status bar ----------------------------------------------------------------------------------------------
    def _bubble(self) -> None:
        """The comet, what is going on, and bars that move with the voice. Up as long as it listens or works; clicks
        go through it and Claude's pictures leave it out, so it is never in the way."""
        from PIL import ImageTk

        tk = self.tk
        k = self.scale = self.root.winfo_fpixels("1i") / 96
        w = self.bubble = tk.Toplevel(self.root, bg=CLAY)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.97)
        self.card = tk.Frame(w, bg=CARD)
        self.card.pack(padx=round(3 * k), pady=round(3 * k))
        self.logo = ImageTk.PhotoImage(picture(round(40 * k)))
        tk.Label(self.card, image=self.logo, bg=CARD, bd=0).pack(
            side="left", padx=(round(14 * k), 0), pady=round(8 * k)
        )
        self.words = tk.Label(
            self.card, fg=INK, bg=CARD, font=("Segoe UI Semibold", 15), wraplength=round(640 * k), justify="left"
        )
        self.words.pack(side="left", padx=round(12 * k))
        self.bars = tk.Canvas(self.card, width=round(46 * k), height=round(34 * k), bg=CARD, highlightthickness=0)
        self.bars.pack(side="left", padx=(0, round(18 * k)))
        self.sticks = [
            self.bars.create_line(0, 0, 0, 0, fill=CLAY, width=round(5 * k), capstyle="round") for _ in range(5)
        ]
        self.heights = [0.0] * 5
        self.busy = False
        self.hide_job = None

    def show(self, text: str, color: str = CLAY, for_ms: int | None = 3500) -> None:
        self.words.config(text=text[:300])
        self.bubble.config(bg=color)
        for stick in self.sticks:
            self.bars.itemconfig(stick, fill=color)
        self.bubble.update_idletasks()
        x = (self.root.winfo_screenwidth() - self.bubble.winfo_reqwidth()) // 2
        self.bubble.geometry(f"+{x}+{round(20 * self.scale)}")
        self.bubble.deiconify()
        self.bubble.lift()
        system.see_through(self.bubble.winfo_id())
        if self.hide_job:
            self.root.after_cancel(self.hide_job)
        self.hide_job = self.root.after(for_ms, self.rest) if for_ms else None

    def rest(self) -> None:
        self.hide_job = None
        if self.busy:
            self.show("Working", for_ms=None)
        elif self.listening.on:
            self.show("Listening", for_ms=None)
        else:
            self.bubble.withdraw()
        self.talk_button_text()
        word = "Working" if self.busy else "Listening" if self.listening.on else ""
        self.root.title(f"{word} - Terminal Velocity" if word else "Terminal Velocity")

    def animate(self) -> None:
        """The bars: as loud as the voice while listening, a steady wave while working."""
        if self.bubble.winfo_viewable():
            now, k = time.monotonic(), self.scale
            for i, stick in enumerate(self.sticks):
                if self.busy:
                    want = 0.45 + 0.4 * math.sin(now * 7 - i * 0.9)
                elif self.listening.on:
                    want = self.listening.level * (0.65 + 0.35 * math.sin(now * 11 + i * 1.9))
                else:
                    want = 0.0
                self.heights[i] += (want - self.heights[i]) * 0.4
                x, half = (5 + 9 * i) * k, (1 + 12 * max(0.0, self.heights[i])) * k
                self.bars.coords(stick, x, 17 * k - half, x, 17 * k + half)
        self.root.after(40, self.animate)

    # --- window: setup, then settings ------------------------------------------------------------------------------
    def window(self) -> None:
        """Show the window. It is on the taskbar the whole time; closing it only minimizes it."""
        self.draw_window()
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.check_claude()

    def ready(self) -> bool:
        return self.facts["claude"] is True and bool(self.facts["speech"]) and settings().get("agreed") is True

    def draw_window(self) -> None:
        w, tk = self.root, self.tk
        for child in w.winfo_children():
            if child is not self.bubble:
                child.destroy()
        self.talk_button = None
        head = tk.Frame(w, bg=PAPER)
        head.pack(anchor="w", pady=(0, 14))
        tk.Label(head, image=self.logo, bg=PAPER).pack(side="left", padx=(0, 12))
        words = tk.Frame(head, bg=PAPER)
        words.pack(side="left")
        tk.Label(words, text="Terminal Velocity", fg=INK, bg=PAPER, font=("Segoe UI Semibold", 20)).pack(anchor="w")
        text = f"Press {self.shortcut} and say what you want." if self.ready() else "Three steps, then you can talk."
        tk.Label(words, text=text, fg=INK2, bg=PAPER, font=("Segoe UI", 11)).pack(anchor="w")
        if self.ready():
            self.draw_settings()
        else:
            self.draw_setup()

    def draw_settings(self) -> None:
        tk = self.tk
        self.talk_button = self.button(self.root, "", self.talk_pressed, size=14)
        self.talk_button.pack(fill="x", pady=(0, 10))
        self.talk_button_text()
        side = self.setting("Shortcut", "Starts and stops listening.")
        for name, _, _ in SHORTCUTS:
            on = name == self.shortcut
            self.button(side, name, lambda n=name: self.tray.choose(n), quiet=not on).pack(side="left", padx=(6, 0))
        self.switch("Comet cursor", "Shows beside your pointer while Claude works.", self.comet_on(), self.flip_comet)
        self.switch(
            "Start with Windows", "Opens by itself when you sign in.", system.starts_with_windows(), self.flip_start
        )
        side = self.setting("Microphone", "Uses the one Windows is set to.")
        self.button(side, "Sound settings", lambda: os.startfile("ms-settings:sound"), quiet=True).pack()
        self.setting("Claude", "Signed in. Runs on your Claude plan, with Haiku.")
        foot = tk.Frame(self.root, bg=PAPER)
        foot.pack(fill="x", pady=(12, 0))
        text = "Press Esc twice to stop everything."
        tk.Label(foot, text=text, fg=INK2, bg=PAPER, font=("Segoe UI", 10)).pack(side="left")
        self.button(foot, "Quit", self.quit, quiet=True).pack(side="right")

    def button(self, parent, text: str, action, *, quiet: bool = False, size: int = 11):
        back = "#4A4945" if quiet else "#B5532F"
        style = dict(fg="#FFFFFF", bg=back, activeforeground="#FFFFFF", activebackground=CLAY, relief="flat", bd=0)
        font = ("Segoe UI Semibold", size)
        return self.tk.Button(parent, text=text, command=action, font=font, padx=14, pady=5, cursor="hand2", **style)

    def setting(self, title: str, detail: str):
        """One line of the settings; returns the frame on its right for the controls."""
        tk = self.tk
        f = tk.Frame(self.root, bg=CARD, padx=16, pady=10)
        f.pack(fill="x", pady=3)
        words = tk.Frame(f, bg=CARD)
        words.pack(side="left")
        tk.Label(words, text=title, fg=INK, bg=CARD, font=("Segoe UI Semibold", 12)).pack(anchor="w")
        tk.Label(words, text=detail, fg=INK2, bg=CARD, font=("Segoe UI", 10)).pack(anchor="w")
        side = tk.Frame(f, bg=CARD)
        side.pack(side="right", padx=(40, 0))
        return side

    def switch(self, title: str, detail: str, on: bool, flip) -> None:
        self.button(self.setting(title, detail), "On" if on else "Off", flip, quiet=not on).pack()

    def talk_pressed(self) -> None:
        self.listening.toggle()
        if self.listening.on:
            self.root.iconify()  # out of the way of what Claude is about to look at

    def talk_button_text(self) -> None:
        if self.talk_button is not None:
            self.talk_button.config(text="Stop listening" if self.listening.on else "Start talking")

    def comet_on(self) -> bool:
        return settings().get("comet", True) is not False

    def flip_comet(self) -> None:
        save(comet=not self.comet_on())
        self.draw_window()

    def flip_start(self) -> None:
        system.start_with_windows(not system.starts_with_windows())
        self.draw_window()

    def draw_setup(self) -> None:
        claude, speech, progress = self.facts["claude"], self.facts["speech"], self.facts["progress"]
        if claude is None:
            detail = "Opens a window that runs Anthropic's installer."
            self.row("1  Install Claude Code", detail, False, "Install", self.install)
        else:
            detail = {"checking": "Checking", True: "Signed in. No API key needed."}.get(
                claude, "Uses your Claude plan."
            )
            self.row(
                "1  Sign in to Claude", detail, claude is True, "Sign in" if claude is False else None, self.sign_in
            )
        detail = "Turns your voice into text on this PC. About 670 MB."
        if progress is not None:
            detail = f"Downloading, {progress}%"
        self.row("2  Speech model", detail, bool(speech), None if progress is not None else "Download", self.download)
        agreed = settings().get("agreed") is True
        self.row("3  Mouse, keyboard and screen", AGREE, agreed, "I agree", self.agree)

    def row(self, title: str, detail: str, done: bool, button: str | None, action) -> None:
        tk = self.tk
        f = tk.Frame(
            self.root,
            bg=CARD,
            padx=16,
            pady=12,
            highlightthickness=1,
            highlightbackground=OK if done else "#4A4945",
        )
        f.pack(fill="x", pady=5)
        words = tk.Frame(f, bg=CARD)
        words.pack(side="left", fill="x", expand=True)
        tk.Label(words, text=title, fg=INK, bg=CARD, font=("Segoe UI Semibold", 12)).pack(anchor="w")
        tk.Label(words, text=detail, fg=INK2, bg=CARD, font=("Segoe UI", 10), wraplength=430, justify="left").pack(
            anchor="w"
        )
        if done:
            tk.Label(f, text="Done", fg=OK, bg=CARD, font=("Segoe UI Semibold", 11)).pack(side="right", padx=(16, 0))
        elif button:
            self.button(f, button, action).pack(side="right", padx=(16, 0))

    def check_claude(self) -> None:
        def work() -> None:
            self.facts["claude"] = signed_in()
            self.say("facts", "")

        threading.Thread(target=work, daemon=True).start()

    def install(self) -> None:
        command = "irm https://claude.ai/install.ps1 | iex"
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
            creationflags=system.NEW_CONSOLE,
        )
        self.watch_claude()

    def sign_in(self) -> None:
        claude = find_claude()
        if claude:
            subprocess.Popen([claude, "auth", "login"], creationflags=system.NEW_CONSOLE)
            self.watch_claude()

    def watch_claude(self, tries: int = 100) -> None:
        self.check_claude()
        if self.facts["claude"] is not True and tries:
            self.root.after(3000, self.watch_claude, tries - 1)

    def download(self) -> None:
        self.facts["progress"] = 0

        def progress(part: float) -> None:
            percent = int(part * 100)
            if percent != self.facts["progress"]:
                self.facts["progress"] = percent
                self.say("facts", "")

        def work() -> None:
            try:
                local_speech.install(SPEECH, progress)
                self.facts["speech"] = local_speech.installed(SPEECH)
            except Exception as exc:
                self.say("problem", f"The download failed: {str(exc)[:120]}")
            self.facts["progress"] = None
            self.say("facts", "")

        threading.Thread(target=work, daemon=True).start()
        self.draw_window()

    def agree(self) -> None:
        save(agreed=True)
        self.draw_window()
        if self.ready():
            self.show("Starting", for_ms=None)
        self.begin()

    # --- running -------------------------------------------------------------------------------------------------
    def begin(self) -> None:
        """Start what may run now: nothing sees the screen or reaches Claude before the user agreed and signed in."""
        if settings().get("agreed") is True and self.facts["claude"] is True:
            self.helpers.start("brain")
            self.helpers.start("talk")
            self.root.after(2500, self.helpers.start, "client")
            if self.facts["speech"]:
                self.listening.warm()

    def handle(self, kind: str, text: str) -> None:
        if kind in ("heard", "working"):
            self.busy = True
            if self.comet_on():
                self.comet.show()
        elif kind in ("say", "resting", "stopped", "problem"):
            self.busy = False
            self.comet.hide()
        if kind in ("working", "resting") and not self.hide_job:
            self.rest()
        if kind not in ("say", "heard"):  # what was said is shown, never logged
            print(f"{time.strftime('%H:%M:%S')} {kind} {text}", file=sys.stderr, flush=True)
        if kind == "menu":
            if text == "talk":
                self.listening.toggle() if self.ready() else self.window()
            elif text == "setup":
                self.window()
            elif text.startswith("shortcut "):
                self.shortcut = text.removeprefix("shortcut ")
                self.draw_window()
            elif text == "shortcut-taken":
                self.shortcut = "the comet icon by the clock"
                self.draw_window()
            elif text == "opened":
                self.show(f"Terminal Velocity is on. Press {self.shortcut} to talk.", OK, 7000)
                self.window()
            elif text == "quit":
                self.quit()
        elif kind == "setup":
            self.window()
        elif kind == "facts":
            self.draw_window()
            self.begin()
        elif kind == "ready":
            if not self.welcomed:  # once: the client also says it after a restart
                self.welcomed = True
                if self.setting_up:
                    self.root.iconify()
                if not self.listening.on:
                    self.show(f"Ready. Press {self.shortcut} and say what you want.", OK, 12000)
        elif kind == "listening":
            self.rest()
        elif kind == "heard":
            self.show(text, for_ms=2000)
        elif kind == "say":
            self.show(text, OK if text.startswith("\u2713") else CLAY, 2500 if len(text) < 4 else 7000)
        elif kind == "problem":
            self.show(text, "#FF5577", 7000)
        elif kind == "stopped":
            threading.Thread(target=post, args=("stop",), daemon=True).start()
            self.show("Stopped")
        elif kind == "idle":
            self.show("Not listening", for_ms=1200)

    def poll(self) -> None:
        while True:
            try:
                kind, text = self.events.get_nowait()
            except queue.Empty:
                break
            self.handle(kind, text)
        self.root.after(30, self.poll)

    def quit(self) -> None:
        self.helpers.quit()
        self.tray.close()
        self.root.after(150, self.root.destroy)

    def run(self) -> None:
        threading.Thread(target=self._apps, daemon=True).start()
        self.tray.start()
        self.comet.start()
        self.poll()
        self.animate()
        self.check_claude()
        self.setting_up = not (self.facts["speech"] and settings().get("agreed") is True)
        if self.setting_up:
            self.window()
        else:
            self.draw_window()
            self.root.iconify()
        self.root.mainloop()

    def _apps(self) -> None:
        try:
            system.list_apps()
        except Exception as exc:
            print(f"app list: {type(exc).__name__}", file=sys.stderr)


def main() -> int:
    if sys.platform != "win32":
        print("This is the Windows app. On a Mac, run: make app", file=sys.stderr)
        return 2
    import win32api
    import win32event
    import winerror

    from .._win32 import ensure_dpi_aware

    lock = win32event.CreateMutex(None, False, "Local\\TerminalVelocity")
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        import win32con
        import win32gui

        running = win32gui.FindWindow("TerminalVelocityTray", None)
        if running:  # say so, instead of a double-click that does nothing
            win32gui.PostMessage(running, win32con.WM_USER + OPENED, 0, 0)
        return 0
    ensure_dpi_aware()
    system.name_for_taskbar()
    if sys.stderr is None:  # pythonw.exe: without this, errors vanish
        LOGS.mkdir(parents=True, exist_ok=True)
        sys.stderr = open(LOGS / "app.log", "w", encoding="utf-8", buffering=1)
    App().run()
    del lock
    return 0
