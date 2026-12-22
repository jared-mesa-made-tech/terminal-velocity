"""Terminal Velocity on Windows.

One small program: a tray icon, Control+Space to start or stop talking, a bubble that says what is going on, and a setup
window. It runs three helpers and restarts them when they end: the brain (safety gate, screen, `serve`), the live Claude
session (`talk`), and the Rust client that sees the screen and uses the mouse and keyboard. The client starts only after
the user said yes to that here.
"""

from __future__ import annotations

import asyncio
import json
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
from ..talk import find_claude
from . import system

SETTINGS = system.HOME / "windows.json"
LOGS = system.HOME / "logs"
BRAIN, TALK = 8865, 8870
MODEL = "claude-haiku-5-5"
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
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self._run, daemon=True, name="voice").start()
        self.voice = None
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
        self.on = True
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
        message, taskbar = con.WM_USER + 20, gui.RegisterWindowMessage("TaskbarCreated")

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

        self.items = [("Start or stop talking\tCtrl+Space", "talk"), ("Setup", "setup"), ("", ""), ("Quit", "quit")]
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
            "Terminal Velocity (Ctrl+Space)",
        )
        self.add = lambda: gui.Shell_NotifyIcon(gui.NIM_ADD, data)
        try:
            self.add()
        except gui.error:  # no taskbar yet (just signed in): it comes with TaskbarCreated, and the shortcut works
            pass
        import ctypes

        # MOD_CONTROL | MOD_NOREPEAT, VK_SPACE
        if not ctypes.windll.user32.RegisterHotKey(ctypes.c_void_p(self.hwnd), 1, 0x0002 | 0x4000, 0x20):
            self.act("shortcut-taken")
        gui.PumpMessages()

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
        self.root.iconbitmap(str(Path(__file__).with_name("icon.ico")))
        self.helpers = Helpers(self.say)
        self.listening = Listening(self.say)
        self.tray = Tray(lambda what: self.say("menu", what))
        self.setup_window = None
        self.facts: dict[str, object] = {
            "claude": "checking",
            "speech": local_speech.installed(SPEECH),
            "progress": None,
        }
        self._bubble()

    def say(self, kind: str, text: str) -> None:
        self.events.put((kind, text))

    # --- bubble --------------------------------------------------------------------------------------------------
    def _bubble(self) -> None:
        tk = self.tk
        w = self.bubble = tk.Toplevel(self.root, bg=CARD)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        self.dot = tk.Label(w, text="\u25cf", fg=CLAY, bg=CARD, font=("Segoe UI", 12))
        self.dot.pack(side="left", padx=(16, 6), pady=10)
        self.words = tk.Label(w, fg=INK, bg=CARD, font=("Segoe UI Semibold", 12), wraplength=520, justify="left")
        self.words.pack(side="left", padx=(0, 18), pady=10)
        self.hide_job = None

    def show(self, text: str, color: str = CLAY, for_ms: int | None = 3500) -> None:
        self.words.config(text=text[:300])
        self.dot.config(fg=color)
        self.bubble.update_idletasks()
        x = (self.root.winfo_screenwidth() - self.bubble.winfo_reqwidth()) // 2
        self.bubble.geometry(f"+{x}+24")
        self.bubble.deiconify()
        if self.hide_job:
            self.root.after_cancel(self.hide_job)
        self.hide_job = self.root.after(for_ms, self.rest) if for_ms else None

    def rest(self) -> None:
        self.hide_job = None
        if self.listening.on:
            self.show("Listening", for_ms=None)
        else:
            self.bubble.withdraw()

    # --- setup ---------------------------------------------------------------------------------------------------
    def setup(self) -> None:
        if self.setup_window is not None and self.setup_window.winfo_exists():
            self.setup_window.lift()
            return
        w = self.setup_window = self.tk.Toplevel(self.root, bg=PAPER, padx=28, pady=22)
        w.title("Terminal Velocity setup")
        w.iconbitmap(str(Path(__file__).with_name("icon.ico")))
        w.resizable(False, False)
        self.draw_setup()
        self.check_claude()

    def ready(self) -> bool:
        return self.facts["claude"] is True and bool(self.facts["speech"]) and settings().get("agreed") is True

    def draw_setup(self) -> None:
        w = self.setup_window
        if w is None or not w.winfo_exists():
            return
        tk = self.tk
        for child in w.winfo_children():
            child.destroy()
        tk.Label(w, text="Set up Terminal Velocity", fg=INK, bg=PAPER, font=("Segoe UI Semibold", 20)).pack(anchor="w")
        tk.Label(w, text="Talk to your PC and Claude does it.", fg=INK2, bg=PAPER, font=("Segoe UI", 11)).pack(
            anchor="w", pady=(0, 14)
        )
        claude, speech, progress = self.facts["claude"], self.facts["speech"], self.facts["progress"]
        if claude is None:
            self.row(
                "1  Install Claude Code",
                "Opens a window that runs Anthropic's installer.",
                False,
                "Install",
                self.install,
            )
        else:
            detail = (
                "Checking"
                if claude == "checking"
                else "Signed in. No API key needed."
                if claude
                else "Uses your Claude plan."
            )
            self.row(
                "1  Sign in to Claude", detail, claude is True, "Sign in" if claude is False else None, self.sign_in
            )
        detail = (
            f"Downloading, {progress}%"
            if progress is not None
            else "Turns your voice into text on this PC. About 670 MB."
        )
        self.row("2  Speech model", detail, bool(speech), None if progress is not None else "Download", self.download)
        agreed = settings().get("agreed") is True
        self.row("3  Mouse, keyboard and screen", AGREE, agreed, "I agree", self.agree)
        text = (
            "Press Ctrl+Space and say what you want. Press again to stop."
            if self.ready()
            else "Three steps, then you can talk."
        )
        tk.Label(w, text=text, fg=INK, bg=PAPER, font=("Segoe UI Semibold", 11)).pack(anchor="w", pady=(14, 0))

    def row(self, title: str, detail: str, done: bool, button: str | None, action) -> None:
        tk = self.tk
        f = tk.Frame(
            self.setup_window,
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
            style = dict(fg="#FFFFFF", bg="#B5532F", activeforeground="#FFFFFF", activebackground=CLAY, relief="flat")
            tk.Button(f, text=button, command=action, font=("Segoe UI Semibold", 11), padx=16, pady=5, **style).pack(
                side="right", padx=(16, 0)
            )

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
        self.draw_setup()

    def agree(self) -> None:
        save(agreed=True)
        self.draw_setup()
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
        if kind == "menu":
            if text == "talk":
                self.listening.toggle() if self.ready() else self.setup()
            elif text == "setup":
                self.setup()
            elif text == "shortcut-taken":
                self.show("Another program uses Ctrl+Space. Click the tray icon to talk.", for_ms=7000)
            elif text == "quit":
                self.quit()
        elif kind == "setup":
            self.setup()
        elif kind == "facts":
            self.draw_setup()
            self.begin()
        elif kind == "listening":
            self.show("Listening", for_ms=None)
        elif kind == "heard":
            self.show(text)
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
        self.poll()
        self.check_claude()
        if not (self.facts["speech"] and settings().get("agreed") is True):
            self.setup()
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
        return 0  # already in the tray
    ensure_dpi_aware()
    App().run()
    del lock
    return 0
