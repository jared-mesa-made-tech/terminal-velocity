"""Terminal Velocity: early send, the talk-loop safety rule, terminal_velocity_do and the talk server's filters."""

import asyncio
from types import SimpleNamespace

import pytest

from terminal_velocity.server.dispatch import WireGate
from terminal_velocity.server.session import drop_sent, sounds_finished
from terminal_velocity.talk import FILLERS, INTERRUPT, Talk


@pytest.mark.parametrize(
    "text,done",
    [
        ("Open Chrome and go to wikipedia.org.", True),
        ("Scroll down a bit.", True),
        ("Search Wikipedia for Boston Terrier.", True),
        ("What time is it?", True),
        ("Open Chrome and.", False),  # dangling word
        ("Open the", False),  # no end punctuation
        ("Um.", False),  # one word
        ("", False),
    ],
)
def test_sounds_finished(text, done):
    assert sounds_finished(text) is done


def test_drop_sent_passes_on_only_new_words():
    assert drop_sent("Open Chrome. Then go to wikipedia.org.", "Open Chrome.") == "Then go to wikipedia.org."
    assert drop_sent("Open Chrome.", "Open Chrome.") == ""
    assert drop_sent("Something else.", "Open Chrome.") == "Something else."
    assert drop_sent("Open Chrome.", None) == "Open Chrome."


def gate(front):
    g = WireGate.__new__(WireGate)
    g.front_app = staticmethod(lambda: front)
    return g


def verdict(reason, risk):
    return SimpleNamespace(reason=reason, risk=risk)


def line(raw):
    return SimpleNamespace(raw=raw)


def test_talk_allows_only_low_risk_unknown_focus_outside_chat_apps():
    unknown = "the focused element is unknown"
    assert gate("com.google.Chrome").talk_allows(verdict(unknown, 0.1), line("press return"))
    assert not gate("com.google.Chrome").talk_allows(verdict(unknown, 0.9), line("press return"))  # risky
    assert not gate("com.google.Chrome").talk_allows(verdict(unknown, None), line("press return"))  # no score
    assert not gate("com.hnc.Discord").talk_allows(verdict(unknown, 0.1), line("press return"))  # chat app
    assert not gate("com.apple.MobileSMS").talk_allows(verdict(unknown, 0.1), line('type "hi"'))
    assert not gate("com.google.Chrome").talk_allows(verdict("risk 1.00 >= 0.6", 1.0), line("press cmd+delete"))
    assert not gate(None).talk_allows(verdict(unknown, 0.1), line("press return"))  # front app unknown


def test_talk_allows_delete_in_browsers_only():
    held = verdict("risk 1.00 >= 0.6", 1.0)
    assert gate("com.google.Chrome").talk_allows(held, line("press delete"))
    assert gate("com.apple.Safari").talk_allows(held, line("press forwarddelete"))
    assert not gate("com.apple.mail").talk_allows(held, line("press delete"))  # deletes mail
    assert not gate("com.apple.finder").talk_allows(held, line("press delete"))
    assert not gate("com.google.Chrome").talk_allows(held, line("press cmd+delete"))


def test_chat_confirm_holds_until_confirmed():
    g = gate("com.hnc.Discord")
    v = verdict("risk 1.00 >= 0.6", 1.0)
    assert not g.ask_in_chat(SimpleNamespace(raw='type "hi"'), v, {"confirmed": False})
    assert "ask the user in the chat" in v.reason
    assert g.ask_in_chat(SimpleNamespace(raw='type "hi"'), verdict("x", 1.0), {"confirmed": True})


def test_talk_filters():
    assert {"um", "uh", "okay"} <= FILLERS
    for said in ("stop", "wait a second", "whoa", "hold on", "cancel that"):
        assert INTERRUPT.match(said)
    assert not INTERRUPT.match("open calculator")


def test_talk_ignores_fillers_without_starting_a_session():
    t = Talk("claude-haiku-5-5")
    out = asyncio.run(t.say("Um."))
    assert out == {"ok": False, "ignored": True}
    assert t.proc is None


def test_terminal_velocity_do_returns_results_and_a_screenshot_in_one_call():
    import base64
    import io

    from PIL import Image

    from terminal_velocity import mcp

    buf = io.BytesIO()
    Image.new("RGB", (2560, 1440), "white").save(buf, "JPEG")
    calls = []

    class Bridge:
        async def call(self, op, **args):
            calls.append(op)
            if op == "act":
                return [f"{x} (ok)" for x in args["lines"]]
            return {"jpeg": base64.b64encode(buf.getvalue()).decode(), "seq": 3, "mode": "drive"}

        async def close(self):
            pass

    server = mcp.build(Bridge())

    async def run(**kw):
        return await server.call_tool("terminal_velocity_do", kw)

    out = asyncio.run(run(lines=["press cmd+l"], settle_ms=0))
    blocks = out[0] if isinstance(out, tuple) else out
    assert calls == ["act", "settle"]
    assert any(getattr(b, "type", "") == "image" for b in blocks)
    img = next(b for b in blocks if getattr(b, "type", "") == "image")
    assert Image.open(io.BytesIO(base64.b64decode(img.data))).width == 1280  # scaled for the model

    calls.clear()
    out = asyncio.run(run(lines=["press return"], settle_ms=0, final=True))
    blocks = out[0] if isinstance(out, tuple) else out
    assert calls == ["act"]  # final: no closing screenshot
    assert not any(getattr(b, "type", "") == "image" for b in blocks)


def test_talk_allows_closing_and_quitting():
    held = verdict("closes a window, tab or app: cmd+w", None)
    assert gate("com.google.Chrome").talk_allows(held, line("press cmd+w"))
    assert gate("com.apple.reminders").talk_allows(held, line("press cmd+q"))
    assert not gate("com.apple.reminders").talk_allows(held, line("press cmd+delete"))


def test_talk_server_refuses_requests_without_the_token_or_from_a_browser():
    async def run():
        t = Talk("claude-haiku-5-5", token="s3cret")
        server = await asyncio.start_server(t.handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]

        async def ask(headers):
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(
                (
                    "GET /health HTTP/1.1\r\nHost: x\r\n"
                    + "".join(f"{k}: {v}\r\n" for k, v in headers.items())
                    + "\r\n"
                ).encode()
            )
            await w.drain()
            first = (await r.readline()).decode()
            w.close()
            return first.split()[1]

        out = (
            await ask({}),
            await ask({"X-Talk-Token": "wrong"}),
            await ask({"X-Talk-Token": "s3cret", "Origin": "https://evil.example"}),
            await ask({"X-Talk-Token": "s3cret"}),
        )
        server.close()
        return out

    assert asyncio.run(run()) == ("403", "403", "403", "200")


def _settle_session():
    from terminal_velocity.config import Config
    from terminal_velocity.server.session import Session

    s = Session(Config())
    s.capture = object()  # frames come from the test, not the screen
    return s


def test_settle_returns_once_the_screen_stops_changing():
    from terminal_velocity.types import Frame

    s = _settle_session()
    try:

        async def run():
            s.ring.push(Frame(b"\xff\xd8a", 1280, 800, s.clock.now()))

            async def moving():
                for i in range(5):  # a page loading: a changed frame every 100 ms for 0.5 s
                    await asyncio.sleep(0.1)
                    s.ring.push(Frame(b"\xff\xd8b%d" % i, 1280, 800, s.clock.now()))

            mover = asyncio.create_task(moving())
            out = await s.call("settle", min_ms=0, quiet_ms=250, max_ms=3000)
            await mover
            return out

        out = asyncio.run(run())
        assert out["settled"] and out["changes"] >= 4
        assert 600 <= out["waited_ms"] < 1400  # 0.5 s of motion + 0.25 s quiet, not the 3 s cap
    finally:
        s.tasks.close()


def test_settle_on_a_still_screen_is_quick_and_watch_times_out():
    from terminal_velocity.types import Frame

    s = _settle_session()
    try:

        async def run():
            s.ring.push(Frame(b"\xff\xd8a", 1280, 800, s.clock.now()))
            settled = await s.call("settle", min_ms=0, quiet_ms=200, max_ms=3000)
            watched = await s.call("watch", after_seq=s.ring.seq, timeout_ms=200)

            async def later():
                await asyncio.sleep(0.1)
                s.ring.push(Frame(b"\xff\xd8c", 1280, 800, s.clock.now()))

            asyncio.create_task(later())
            seen = await s.call("watch", after_seq=s.ring.seq, timeout_ms=2000)
            return settled, watched, seen

        settled, watched, seen = asyncio.run(run())
        assert settled["settled"] and settled["waited_ms"] < 450
        assert watched["changed"] is False
        assert seen["changed"] is True and seen["waited_ms"] < 1000
    finally:
        s.tasks.close()


def test_recipes_save_match_and_refuse_click_spots(tmp_path, monkeypatch):
    from terminal_velocity.talk import recipes

    monkeypatch.setattr(recipes, "FILE", tmp_path / "recipes.json")
    shown, found = recipes.take(
        "✓\nRECIPE: export a Pages document as PDF => press cmd+shift+e? no: File menu, Export To, PDF, Next, Export"
    )
    assert shown == "✓" and len(found) == 1
    assert recipes.save(*found[0])
    assert not recipes.save("rename a file in Finder", "click 412 230 then type the name")  # a click spot
    hit = recipes.find("can you export this pages doc to a pdf")
    assert hit and "Export To" in hit["steps"]
    assert recipes.find("open the calculator") is None
    # the same job saved again replaces the old one
    recipes.save("export a Pages document as PDF", "File menu, Export To, PDF, Export")
    assert len(recipes.load()) == 1


def test_recipe_lookup_is_instant_with_a_full_book(tmp_path, monkeypatch):
    import time

    from terminal_velocity.talk import recipes

    monkeypatch.setattr(recipes, "FILE", tmp_path / "recipes.json")
    for i in range(recipes.MAX):
        recipes.save(f"job number {i} in app {i}", "press cmd+n then type the thing")
    t = time.perf_counter()
    recipes.find("do job number 150 in app 150 please")
    assert time.perf_counter() - t < 0.02


def test_a_request_is_answered_before_the_screen_is_asked_for():
    """The brain waits for this answer and the picture comes from the brain: asking first left each waiting for the
    other until the brain gave up, which cost 2 s and showed a false "That did not work"."""

    async def run():
        t = Talk("test")
        answered, sent = asyncio.Event(), []
        t.log = lambda *a, **k: None

        async def drain():
            pass

        t.proc = SimpleNamespace(returncode=None, stdin=SimpleNamespace(write=sent.append, drain=drain))

        async def screen():
            await answered.wait()  # the brain is busy until it has its answer
            return None, "drive"

        t.screen = screen
        out = [await asyncio.wait_for(t.say(words), 0.5) for words in ("open the calculator", "now add two")]
        assert out == [{"ok": True}] * 2 and not sent
        answered.set()
        await asyncio.wait_for(t.sending, 1)
        return sent

    sent = asyncio.run(run())
    assert ["calculator" in str(m) for m in sent] == [True, False]


def test_a_request_stopped_while_the_picture_is_taken_is_not_sent():
    async def run():
        t = Talk("test")
        sent = []
        t.log = lambda *a, **k: None
        t.proc = SimpleNamespace(returncode=None, stdin=SimpleNamespace(write=sent.append))

        async def screen():
            t.proc.returncode = -15  # "stop"
            return None, "drive"

        t.screen = screen
        await t.say("open the calculator")
        await t.sending
        return sent

    assert asyncio.run(run()) == []


@pytest.mark.parametrize("room_db", [-60, -46, -38])
def test_a_pause_is_found_in_a_noisy_room(room_db):
    """Judged against fixed levels, a fan or a laptop microphone hid every pause and nothing was sent early."""
    import random
    import struct

    from terminal_velocity.audio.early import EarlyTranscriber

    def noise(ms, db):
        rng = random.Random(ms)
        return b"".join(struct.pack("<h", int(rng.gauss(0, 32768 * 10 ** (db / 20)))) for _ in range(24 * ms))

    async def started(under):
        class STT:
            async def transcribe(self, pcm, rate):
                return "Open the calculator."

        e, audio = EarlyTranscriber(STT(), 24000, under_voice_db=under, pause_ms=350), bytearray()
        for chunk in (noise(900, -20), noise(500, room_db)):
            for i in range(0, len(chunk), 1920):
                audio += chunk[i : i + 1920]
                e.feed(chunk[i : i + 1920], audio)
                await asyncio.sleep(0)
        return e.stats.started, await e.take()

    assert asyncio.run(started(16.0)) == (1, "Open the calculator.")
    if room_db > -50:
        assert asyncio.run(started(None))[0] == 0  # the fixed limits alone never see this pause
