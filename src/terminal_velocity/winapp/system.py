"""What the Windows app needs from Windows: microphone, shortcut, app list, child processes. ctypes and pywin32 only."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path

NO_WINDOW = 0x08000000
NEW_CONSOLE = 0x00000010
HOME = Path.home() / ".terminalvelocity"
APPS = HOME / "windows-apps.json"


def python() -> str:
    """The console Python next to this one: pythonw.exe has no output to read."""
    here = Path(sys.executable)
    console = here.with_name("python.exe")
    return str(console if console.is_file() else here)


def name_for_taskbar() -> None:
    """Its own icon on the taskbar, not Python's."""
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ai.terminalvelocity.app")


RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def starts_with_windows() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as key:
            return bool(winreg.QueryValueEx(key, "Terminal Velocity")[0])
    except OSError:
        return False


def start_with_windows(on: bool) -> None:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            quiet = Path(sys.executable).with_name("pythonw.exe")
            command = f'"{quiet}" -m terminal_velocity.cli app'
            winreg.SetValueEx(key, "Terminal Velocity", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "Terminal Velocity")
            except FileNotFoundError:
                pass


def see_through(window: int, captured: bool = False) -> None:
    """Clicks pass through this window, it never takes the keyboard, its corners are round, and captures leave it out."""
    user = ctypes.WinDLL("user32")
    user.GetAncestor.restype = ctypes.c_void_p
    top = ctypes.c_void_p(user.GetAncestor(ctypes.c_void_p(window), 2))  # GA_ROOT
    style = user.GetWindowLongW(top, -20)  # GWL_EXSTYLE: LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE
    user.SetWindowLongW(top, -20, style | 0x80000 | 0x20 | 0x80 | 0x08000000)
    user.SetWindowDisplayAffinity(top, 0 if captured else 0x11)
    ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(top, 33, ctypes.byref(ctypes.c_int(2)), 4)


# --- installed apps ---------------------------------------------------------------------------------------------
def list_apps() -> int:
    """Write the Start menu's apps (name to id) for `open "App"` (clients/core/src/apps.rs)."""
    command = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | Select-Object Name,AppID | ConvertTo-Json"
    )
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        timeout=60,
        creationflags=NO_WINDOW,
    )
    rows = json.loads(done.stdout.decode("utf-8", "replace") or "[]")
    rows = rows if isinstance(rows, list) else [rows]
    apps = {str(r["Name"]): str(r["AppID"]) for r in rows if r.get("Name") and r.get("AppID")}
    HOME.mkdir(parents=True, exist_ok=True)
    temporary = APPS.with_suffix(".tmp")
    temporary.write_text(json.dumps(apps, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, APPS)
    return len(apps)


# --- child processes --------------------------------------------------------------------------------------------
class Children:
    """Programs that end with this one, even when it is killed (a job object that closes with it)."""

    def __init__(self) -> None:
        import win32job

        self.job = win32job.CreateJobObject(None, "")
        info = win32job.QueryInformationJobObject(self.job, win32job.JobObjectExtendedLimitInformation)
        info["BasicLimitInformation"]["LimitFlags"] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(self.job, win32job.JobObjectExtendedLimitInformation, info)

    def start(self, command: list[str], env: dict[str, str], log: Path | None = None) -> subprocess.Popen:
        import win32job

        out = open(log, "ab") if log else subprocess.PIPE
        try:
            p = subprocess.Popen(
                command,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                creationflags=NO_WINDOW,
            )
        finally:
            if log:
                out.close()
        win32job.AssignProcessToJobObject(self.job, int(p._handle))
        return p


# --- microphone -------------------------------------------------------------------------------------------------
class WaveFormat(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("tag", wintypes.WORD),
        ("channels", wintypes.WORD),
        ("rate", wintypes.DWORD),
        ("bytes_per_second", wintypes.DWORD),
        ("align", wintypes.WORD),
        ("bits", wintypes.WORD),
        ("extra", wintypes.WORD),
    ]


class WaveHeader(ctypes.Structure):
    _fields_ = [
        ("data", ctypes.c_void_p),
        ("length", wintypes.DWORD),
        ("recorded", wintypes.DWORD),
        ("user", ctypes.c_void_p),
        ("flags", wintypes.DWORD),
        ("loops", wintypes.DWORD),
        ("next", ctypes.c_void_p),
        ("reserved", ctypes.c_void_p),
    ]


class Microphone:
    """The default microphone as 40 ms chunks of 24 kHz mono PCM16, on its own thread. Open only while listening."""

    CHUNK = 1920
    BUFFERS = 8

    def __init__(self, on_chunk: Callable[[bytes], None], on_error: Callable[[str], None]):
        self.on_chunk, self.on_error = on_chunk, on_error
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(self._stop,), daemon=True, name="microphone")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(2)

    def _run(self, stop: threading.Event) -> None:
        mm = ctypes.WinDLL("winmm")
        handle = ctypes.c_void_p()
        fmt = WaveFormat(1, 1, 24_000, 48_000, 2, 16, 0)
        code = mm.waveInOpen(ctypes.byref(handle), ctypes.c_uint(0xFFFFFFFF), ctypes.byref(fmt), None, None, 0)
        if code:
            self.on_error("No microphone. Check Windows Settings > Privacy & security > Microphone.")
            return
        size = ctypes.sizeof(WaveHeader)
        blocks = [ctypes.create_string_buffer(self.CHUNK) for _ in range(self.BUFFERS)]
        heads = [WaveHeader(ctypes.cast(b, ctypes.c_void_p), self.CHUNK) for b in blocks]
        try:
            for h in heads:
                mm.waveInPrepareHeader(handle, ctypes.byref(h), size)
                mm.waveInAddBuffer(handle, ctypes.byref(h), size)
            mm.waveInStart(handle)
            i, last = 0, time.monotonic()
            while not stop.is_set():
                h = heads[i]
                if not h.flags & 1:  # WHDR_DONE
                    if time.monotonic() - last > 4:
                        self.on_error("The microphone stopped sending sound.")
                        return
                    time.sleep(0.008)
                    continue
                last = time.monotonic()
                self.on_chunk(ctypes.string_at(h.data, h.recorded))
                h.flags &= ~1
                h.recorded = 0
                mm.waveInAddBuffer(handle, ctypes.byref(h), size)
                i = (i + 1) % self.BUFFERS
        finally:
            mm.waveInReset(handle)
            for h in heads:
                mm.waveInUnprepareHeader(handle, ctypes.byref(h), size)
            mm.waveInClose(handle)
