"""The Windows app's parts that need no Windows: hands-free listening, the instructions, where Claude Code is found."""

import asyncio
import os
import random
import struct

import pytest

from terminal_velocity import talk
from terminal_velocity.talk.prompt import PROMPT, prompt_for
from terminal_velocity.winapp.voice import RATE, Voice


def noise(ms, db):
    rng = random.Random(ms)
    return b"".join(struct.pack("<h", int(rng.gauss(0, 32768 * 10 ** (db / 20)))) for _ in range(RATE // 1000 * ms))


class STT:
    """Says how much it was given: one sentence for each second of voice."""

    def __init__(self, *sentences):
        self.sentences = sentences

    async def transcribe(self, pcm, rate):
        return " ".join(self.sentences[: max(1, round(len(pcm) / (2 * rate) / 1.4))])


async def speak(stt, *parts):
    out = []

    async def send(text):
        out.append(text)

    async def stop():
        out.append("<stop>")

    v = Voice(stt, send, stop)
    when = []
    for ms, db in parts:
        pcm = noise(ms, db)
        for i in range(0, len(pcm), 1920):
            v.feed(pcm[i : i + 1920])
            await asyncio.sleep(0)
            await asyncio.sleep(0)
        when.append(list(out))
    while v.jobs:
        await asyncio.gather(*v.jobs)
    return when, out


def test_the_first_sentence_goes_out_while_the_second_is_spoken():
    stt = STT("Open the calculator.", "Work out nine times nine.")
    when, out = asyncio.run(speak(stt, (900, -20), (500, -42), (900, -20), (2000, -42)))
    assert when[1] == ["Open the calculator."]
    assert out == ["Open the calculator.", "Work out nine times nine."]


def test_an_unfinished_sentence_waits_for_the_end():
    when, out = asyncio.run(speak(STT("Open the"), (900, -20), (500, -42), (1500, -42)))
    assert when[1] == [] and out == ["Open the"]


def test_a_spoken_stop_stops_and_is_never_a_request():
    assert asyncio.run(speak(STT("Stop."), (700, -20), (2000, -42)))[1] == ["<stop>"]


def test_a_quiet_room_sends_nothing():
    assert asyncio.run(speak(STT("Thank you."), (4000, -45)))[1] == []


def test_windows_gets_a_pcs_keys_and_no_overlays():
    text = prompt_for("win32")
    assert "Windows PC" in text and "press win" in text and "ctrl+l" in text
    assert "cmd+" not in text and "Spotlight" not in text and "@progress" not in text
    assert "Safety: if a line comes back held" in text
    assert prompt_for("darwin") is PROMPT


@pytest.mark.skipif(os.name == "nt", reason="the paths are made for the test")
def test_the_desktop_apps_claude_code_is_found_newest_first(tmp_path, monkeypatch):
    monkeypatch.setattr(talk, "WINDOWS", True)
    monkeypatch.setattr(talk.shutil, "which", lambda _: None)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert talk.find_claude() is None
    for i, version in enumerate(("2.1.300", "2.1.354")):
        exe = tmp_path / "Claude" / "claude-code" / version / "abc" / "claude.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        os.utime(exe, (1000 + i, 1000 + i))
    assert "2.1.354" in talk.find_claude()


def test_a_muted_microphone_is_said_once():
    from types import SimpleNamespace

    from terminal_velocity.winapp.app import DEAD_CHUNKS, Listening

    said, fed = [], []
    me = SimpleNamespace(
        on=True, dead=0, alive=False, say=lambda kind, _: said.append(kind), voice=SimpleNamespace(feed=fed.append)
    )
    for _ in range(DEAD_CHUNKS * 2):
        Listening._chunk(me, bytes(1920))
    assert said == ["problem"] and len(fed) == DEAD_CHUNKS * 2
    # A headset that sends pure silence between words is not muted.
    me.dead, said[:] = 0, []
    Listening._chunk(me, b"\x00\x10" * 960)
    for _ in range(DEAD_CHUNKS * 2):
        Listening._chunk(me, bytes(1920))
    assert said == []


def test_the_comet_is_drawn_and_glides():
    from terminal_velocity.winapp.cursor import CENTER, CREAM, ORANGE, glide, picture

    image = picture(56)
    assert image.getpixel((0, 55))[3] == 0  # see-through around it
    assert image.getpixel((round(CENTER * 2), round(CENTER * 2))) == (*CREAM, 255)
    assert (*ORANGE, 255) in {image.getpixel((x, x)) for x in range(56)}
    at = (0.0, 0.0)
    for _ in range(25):
        at = glide(at, (100, 50), 0.012)
    assert 99 < at[0] <= 100 and 49.5 < at[1] <= 50


def test_windows_is_told_that_desktop_icons_need_a_double_click():
    from terminal_velocity.talk.prompt import prompt_for

    assert "need a double-click: double X Y" in prompt_for("win32")
    assert "need a double-click: double X Y" not in prompt_for("darwin")
