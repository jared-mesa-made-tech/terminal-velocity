"""The comet beside the pointer while Claude works: one small see-through window that clicks go through.

It follows the real pointer and glides when that jumps, so a click is easy to see coming. It is left out of screen
captures, so Claude never sees it. Its points are the Mac app's (BuddyViews.swift, CometShape).
"""

from __future__ import annotations

import ctypes
import math
import sys
import threading
import time

ORANGE, CREAM = (0xD9, 0x77, 0x57), (0xFA, 0xF9, 0xF5)
CENTER, CORE = 17.423, 4.375
# fmt: off
FLAMES = [
    (3.95, 3.95), (3.98, 4.05), (5.18, 6.02), (6.77, 8.43), (8.68, 11.17), (11.22, 14.59), (11.18, 14.60),
    (10.56, 14.33), (10.15, 14.12), (9.49, 13.73), (8.73, 13.19), (7.59, 12.26), (6.64, 11.32), (5.93, 10.53),
    (3.76, 7.90), (3.92, 8.62), (4.12, 9.34), (4.38, 10.15), (4.67, 10.91), (5.38, 12.51), (6.28, 14.23),
    (7.28, 15.89), (8.45, 17.56), (9.59, 18.99), (10.22, 19.70), (10.79, 20.30), (11.47, 20.94), (12.17, 21.53),
    (12.84, 22.02), (13.50, 22.43), (14.17, 22.76), (14.84, 23.01), (15.50, 23.19), (16.20, 23.30), (16.92, 23.34),
    (17.63, 23.29), (18.34, 23.17), (19.03, 22.97), (19.70, 22.69), (20.33, 22.34), (20.93, 21.91), (21.44, 21.44),
]
OUTLINE = [
    (3.15, 3.15), (2.99, 3.35), (2.87, 3.58), (2.72, 4.28), (2.65, 5.35), (2.71, 6.59), (2.85, 7.70),
    (3.08, 8.83), (3.41, 9.96), (3.83, 11.14), (4.39, 12.45), (5.01, 13.70), (5.74, 15.02), (6.56, 16.36),
    (7.43, 17.64), (8.32, 18.80), (9.23, 19.89), (10.18, 20.91), (10.94, 21.63), (11.69, 22.25), (12.43, 22.79),
    (13.15, 23.22), (13.89, 23.58), (14.64, 23.85), (15.39, 24.05), (16.17, 24.16), (16.99, 24.20), (17.79, 24.14),
    (18.57, 24.01), (19.35, 23.77), (20.08, 23.47), (20.80, 23.07), (21.45, 22.60), (22.06, 22.06),
]
# fmt: on
SIZE = 52  # pixels at 100% display scale
BESIDE = 12  # how far below and right of the pointer the comet's tip rests
LINGER_S = 0.9  # stays this long after the work, so a quick job is still seen
LONGEST_S = 45.0  # gone by then even if the end of a job was missed


def picture(size: int):
    """The comet as a see-through Pillow image."""
    from PIL import Image, ImageDraw

    big = size * 4
    k = big / 28
    image = Image.new("RGBA", (big, big), (*CREAM, 0))
    draw = ImageDraw.Draw(image)
    for half, color in ((OUTLINE, CREAM), (FLAMES, ORANGE)):
        points = half + [(y, x) for x, y in reversed(half[1:-1])]
        draw.polygon([(x * k, y * k) for x, y in points], fill=(*color, 255))
    a, b = (CENTER - CORE) * k, (CENTER + CORE) * k
    draw.ellipse((a, a, b, b), fill=(*CREAM, 255))
    return image.resize((size, size), Image.Resampling.LANCZOS)


def glide(at: tuple[float, float], to: tuple[float, float], dt: float) -> tuple[float, float]:
    """One step toward `to`: most of the way in a tenth of a second, whatever the frame rate."""
    part = 1 - math.exp(-dt * 20)
    return at[0] + (to[0] - at[0]) * part, at[1] + (to[1] - at[1]) * part


class Comet(threading.Thread):
    """show() while Claude works, hide() when it is done; safe from any thread."""

    def __init__(self) -> None:
        super().__init__(daemon=True, name="comet")
        self.until = 0.0
        self.wake = threading.Event()

    def show(self) -> None:
        self.until = time.monotonic() + LONGEST_S
        self.wake.set()

    def hide(self) -> None:
        self.until = min(self.until, time.monotonic() + LINGER_S)

    def run(self) -> None:
        try:
            self._run()
        except Exception as exc:  # the comet is only for show: the app works without it
            print(f"comet: {type(exc).__name__}: {exc}", file=sys.stderr)

    def _run(self) -> None:
        import win32api
        import win32con as con
        import win32gui as gui

        user = ctypes.WinDLL("user32", use_last_error=True)
        scale = user.GetDpiForSystem() / 96
        size, beside = round(SIZE * scale), BESIDE * scale
        wc = gui.WNDCLASS()
        wc.lpszClassName = "TerminalVelocityComet"
        wc.lpfnWndProc = gui.DefWindowProc
        wc.hInstance = win32api.GetModuleHandle(None)
        gui.RegisterClass(wc)
        style = con.WS_EX_LAYERED | con.WS_EX_TRANSPARENT | con.WS_EX_TOPMOST | con.WS_EX_TOOLWINDOW | 0x08000000
        hwnd = gui.CreateWindowEx(style, wc.lpszClassName, "", con.WS_POPUP, 0, 0, size, size, 0, 0, wc.hInstance, None)
        user.SetWindowDisplayAffinity(ctypes.c_void_p(hwnd), 0x11)  # WDA_EXCLUDEFROMCAPTURE
        self._paint(gui, hwnd, size)
        place = con.SWP_NOSIZE | con.SWP_NOACTIVATE | con.SWP_SHOWWINDOW
        while True:
            self.wake.wait()
            self.wake.clear()
            at, last = None, time.monotonic()
            while (now := time.monotonic()) < self.until:
                try:
                    to = gui.GetCursorPos()
                except gui.error:  # the lock screen
                    break
                at = glide(at, to, now - last) if at else to
                last = now
                x, y = round(at[0] + beside), round(at[1] + beside)
                gui.SetWindowPos(hwnd, con.HWND_TOPMOST, x, y, 0, 0, place)
                gui.PumpWaitingMessages()
                time.sleep(0.012)
            gui.ShowWindow(hwnd, con.SW_HIDE)
            gui.PumpWaitingMessages()

    @staticmethod
    def _paint(gui, hwnd: int, size: int) -> None:
        from PIL import Image, ImageChops

        r, g, b, a = picture(size).split()
        r, g, b = (ImageChops.multiply(c, a) for c in (r, g, b))  # Windows wants color already times alpha
        pixels = Image.merge("RGBA", (b, g, r, a)).tobytes()

        class Header(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint32), ("w", ctypes.c_int32), ("h", ctypes.c_int32)] + [
                ("planes", ctypes.c_uint16),
                ("bits", ctypes.c_uint16),
                ("rest", ctypes.c_uint32 * 6),
            ]

        dll = ctypes.WinDLL("gdi32")
        dll.CreateDIBSection.restype = ctypes.c_void_p
        head = Header(40, size, -size, 1, 32)  # a negative height: the first row is the top one
        at = ctypes.c_void_p()
        screen = gui.GetDC(0)
        memory = gui.CreateCompatibleDC(screen)
        bitmap = dll.CreateDIBSection(ctypes.c_void_p(screen), ctypes.byref(head), 0, ctypes.byref(at), None, 0)
        if not bitmap:
            raise OSError("no bitmap")
        ctypes.memmove(at, pixels, len(pixels))
        old = gui.SelectObject(memory, bitmap)
        gui.UpdateLayeredWindow(hwnd, screen, None, (size, size), memory, (0, 0), 0, (0, 0, 255, 1), 2)
        gui.SelectObject(memory, old)
        gui.DeleteObject(bitmap)
        gui.DeleteDC(memory)
        gui.ReleaseDC(0, screen)
