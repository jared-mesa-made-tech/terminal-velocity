"""Terminal Velocity: Terminal Velocity's fast talk loop.

One live Claude Code session (`claude -p`, stream-json, Haiku by default) drives the Mac through
Terminal Velocity's own MCP tool `terminal_velocity_do` (act + fresh screenshot in one call). The app's push-to-talk and
hands-free speech reach it through the brain (`session.talk_forward`), replies come back in the
app's bubble (`talk_say` op). Runs best on Claude Haiku: it is fast enough to feel live.

HTTP on 127.0.0.1 only: POST /say {"text"}, POST /stop, GET /health. No other dependencies.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from . import recipes
from .prompt import prompt_for

PORT = 8870
DEFAULT_MODEL = "claude-haiku-5-5"
FLAG = Path("~/.config/terminalvelocity/talk-forward").expanduser()
OVERLAYS = Path("~/.config/terminalvelocity/talk-overlays").expanduser()  # the app's "Overlays" switch
OVERLAY_NOTE = (
    "(Overlays on: show what you are doing, inside the SAME terminal_velocity_do calls, never extra calls. Start each job "
    'with card 1100 60 "<what you are doing, 2-4 words>" @progress keep, put a box with a short label on what you '
    'click or read, update the card as parts finish, and end with card 1100 60 "Done" @progress. '
    "If you stop early or ask the user something, erase @progress first.)\n"
)
WINDOWS = sys.platform == "win32"
LOG = Path(
    "~/.terminalvelocity/logs/talk-events.log" if WINDOWS else "~/Library/Logs/TerminalVelocity/talk-events.log"
).expanduser()
# A random secret only this user can read. Every request must carry it (header X-Talk-Token): without it any local
# process, or a web page posting to 127.0.0.1 from the browser, could make the session drive the Mac.
TOKEN_FILE = Path("~/.terminalvelocity/talk-token").expanduser()


def find_claude() -> str | None:
    """Claude Code: on PATH, where its installer puts it, or the copy the Claude desktop app keeps (newest first)."""
    name = "claude.exe" if WINDOWS else "claude"
    found = shutil.which("claude")
    if found and not found.lower().endswith((".cmd", ".bat")):  # a script would need a shell to run it
        return found
    direct = Path.home() / ".local" / "bin" / name
    if direct.is_file():
        return str(direct)
    if WINDOWS and os.environ.get("APPDATA"):
        copies = Path(os.environ["APPDATA"], "Claude", "claude-code").glob("*/**/claude.exe")
        newest = max(copies, key=lambda p: p.stat().st_mtime, default=None)
        return str(newest) if newest else None
    return None


def new_token() -> str:
    import secrets

    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(32)
    fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token)
    os.chmod(TOKEN_FILE, 0o600)
    return token


def read_token() -> str | None:
    try:
        return TOKEN_FILE.read_text().strip() or None
    except OSError:
        return None


FILLERS = {"um", "uh", "hmm", "mm", "uh huh", "huh", "ah", "oh", "er", "erm", "yeah", "okay", "ok", "so"}
INTERRUPT = re.compile(r"^(stop|wait|whoa|hold on|no no|dont do that|cancel)\b")


def control_socket() -> str:
    from ..server import socket_path

    return str(socket_path(int(os.getenv("TERMINAL_VELOCITY_PORT", "8865"))))


class Talk:
    def __init__(self, model: str, token: str | None = None):
        self.model = model
        self.token = token
        self.proc: asyncio.subprocess.Process | None = None
        self.busy = False
        self.t0 = 0.0
        self.final_ids: set[str] = set()
        self.shown_done = False
        # v2: context grows by about 900 tokens a screenshot. Past this the session restarts fresh at the next
        # request (Skydive resets its context the same way), carrying the last few requests as a note.
        self.context = 0
        self.reset_at = int(os.getenv("TALK_RESET_TOKENS", "120000"))
        self.recent: list[str] = []
        self.order = asyncio.Lock()  # requests reach Claude in the order they were said
        self.calls = 0  # tool calls for the current request: only jobs that took several looks save a recipe

    # --- events -------------------------------------------------------------------------
    def log(self, kind: str, text: str = "", **kw) -> None:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        rec = {"kind": kind, "text": text, "t": round(time.time() - self.t0, 2) if self.t0 else 0, **kw}
        with LOG.open("a") as f:
            f.write(f"{time.time():.3f} {json.dumps(rec)}\n")

    async def brain(self, op: str, **args):
        request = {"op": op, **args}
        async with asyncio.timeout(2):
            if WINDOWS:  # a loopback port and a token, in a file only this user can read (server/__init__.py)
                end = json.loads(Path(control_socket()).read_text(encoding="utf-8"))
                r, w = await asyncio.open_connection("127.0.0.1", int(end["port"]), limit=16 << 20)
                request["token"] = end["token"]
            else:
                r, w = await asyncio.open_unix_connection(control_socket(), limit=16 << 20)
        try:
            w.write((json.dumps(request) + "\n").encode())
            await w.drain()
            async with asyncio.timeout(20):
                return json.loads(await r.readline())
        finally:
            w.close()

    async def bubble(self, text: str) -> None:
        try:
            await self.brain("talk_say", text=text)
        except Exception as exc:  # the app may be restarting
            self.log("err", f"bubble: {exc}")

    # --- the Claude session ---------------------------------------------------------------
    async def start(self) -> None:
        claude = find_claude() or "claude"
        mcp = {
            "mcpServers": {
                "terminal_velocity": {"command": sys.executable, "args": ["-m", "terminal_velocity.cli", "mcp"]}
            }
        }
        hidden = ",".join(
            f"mcp__terminal_velocity__terminal_velocity_{n}"
            for n in ("observe", "run_task", "task_status", "tasks", "act", "point", "decide", "set_mode")
        )
        cmd = [
            claude,
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--model",
            self.model,
            "--mcp-config",
            json.dumps(mcp),
            "--strict-mcp-config",
            "--setting-sources",
            "",
            "--tools",
            "",
            "--allowedTools",
            "mcp__terminal_velocity__terminal_velocity_do,mcp__terminal_velocity__terminal_velocity_watch,mcp__terminal_velocity__terminal_velocity_stop",
            "--disallowedTools",
            hidden,
            "--append-system-prompt",
            prompt_for(sys.platform),
        ]
        # Always the account Claude Code is signed in with: a stray API key in the environment would bill that instead.
        env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
        env["ENABLE_TOOL_SEARCH"] = "false"
        self.proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(Path.home()),
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=64 << 20,
            creationflags=0x08000000 if WINDOWS else 0,  # no console window behind the app
        )
        asyncio.create_task(self.read())

    async def read(self) -> None:
        proc = self.proc
        async for raw in proc.stdout:
            try:
                ev = json.loads(raw)
            except ValueError:
                continue
            typ = ev.get("type")
            content = (ev.get("message") or {}).get("content")
            if typ == "assistant":
                for b in content or []:
                    if b.get("type") == "text" and b["text"].strip():
                        said, found = recipes.take(b["text"])
                        for when, steps in found:
                            kept = self.calls >= 3 and recipes.save(when, steps)
                            self.log("recipe", f"{when} => {steps}", saved=kept, calls=self.calls)
                        if not said:
                            continue
                        if self.shown_done and len(said) <= 3:
                            continue  # the check mark is already up
                        self.log("say", said)
                        asyncio.create_task(self.bubble(said))
                    elif b.get("type") == "tool_use":
                        inp = b.get("input", {})
                        self.calls += 1
                        if inp.get("final"):
                            self.final_ids.add(b.get("id"))
                        self.log("do", "; ".join(inp.get("lines", [])) or b["name"].split("__")[-1])
            elif typ == "user" and isinstance(content, list):
                for b in content:
                    if b.get("type") != "tool_result" or b.get("tool_use_id") not in self.final_ids:
                        continue
                    body = json.dumps(b.get("content"))
                    bad = [x for x in re.findall(r"\(([a-z_]+)[^)]*\)", body) if x != "ok"]
                    if not bad and "Error" not in body:
                        self.shown_done = True
                        self.log("done", "✓", secs=round(time.time() - self.t0, 1))
                        asyncio.create_task(self.bubble("✓"))
            elif typ == "result":
                u = ev.get("usage") or {}
                self.context = sum(
                    int(u.get(k) or 0)
                    for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                )
                self.busy = False
                self.shown_done = False
                self.log("done", "", secs=round(ev.get("duration_ms", 0) / 1000, 1), turns=ev.get("num_turns"))
        self.busy = False
        self.log("err", "Claude session ended; it restarts on the next message.")

    async def say(self, text: str) -> dict:
        text = text.strip()
        bare = re.sub(r"[^a-z ]", "", text.lower()).strip()
        if not bare or bare in FILLERS:
            self.log("done", f"ignored: {text}")
            return {"ok": False, "ignored": True}
        if self.busy and INTERRUPT.match(bare):
            await self.stop()
            return {"ok": True, "stopped": True}
        note = ""
        if not self.busy and self.context > self.reset_at and self.proc and self.proc.returncode is None:
            self.log("done", f"fresh session (context {self.context} tokens)")
            self.proc.terminate()
            await self.proc.wait()
            self.context = 0
            if self.recent:
                note = "(Fresh session. The user's last requests, oldest first: " + " | ".join(self.recent) + ")\n"
        if self.proc is None or self.proc.returncode is not None:
            await self.start()
        self.t0 = time.time()
        self.busy = True
        self.calls = 0
        self.log("you", text)
        self.recent = (self.recent + [text[:120]])[-5:]
        # Answer now, look at the screen after: the brain waits for this answer, and the picture comes from the brain,
        # so taking it first made each wait for the other until the brain gave up (2 s lost and a false error).
        self.sending = asyncio.create_task(self.send(text, note, self.proc))
        return {"ok": True}

    async def send(self, text: str, note: str, proc) -> None:
        """The words and the screen as it is right now, to the live session."""
        async with self.order:
            shot, mode = await self.screen()
            if mode == "background":
                note += (
                    "(Background mode: you work inside the one app Terminal Velocity shares while the user keeps their own mouse "
                    "and keyboard. Never use open, cmd+space, cmd+tab or anything that brings an app forward: stay in "
                    "this app with its own keys and clicks. If the job needs another app, say so in a few words.)\n"
                )
            if OVERLAYS.exists():
                note += OVERLAY_NOTE
            recipe = recipes.find(text)
            if recipe:
                note += recipes.note(recipe)
                self.log("recipe", f"using: {recipe['when']}")
            content: list[dict] | str = note + text
            if shot:
                # v2 live eyes: the screen as it is right now rides along with the words, so no first look is needed.
                content = [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": shot}},
                    {"type": "text", "text": note + text + "\n(The image is the screen right now, 1280 wide.)"},
                ]
            msg = {"type": "user", "message": {"role": "user", "content": content}}
            if proc is None or proc is not self.proc or proc.returncode is not None:
                return  # stopped while the picture was taken
            try:
                proc.stdin.write((json.dumps(msg) + "\n").encode())
                await proc.stdin.drain()
            except OSError as exc:
                self.busy = False
                self.log("err", f"send: {exc}")

    async def screen(self) -> tuple[str | None, str | None]:
        """The newest frame, 1280 wide, as base64 JPEG, and the input mode; None for what is not known."""
        try:
            data = await self.brain("watch", timeout_ms=0)
            data = (data.get("result") or data) if isinstance(data, dict) else {}
            jpeg, mode = data.get("jpeg"), data.get("mode")
            if not jpeg:
                return None, mode
            import base64
            import io

            from PIL import Image

            im = Image.open(io.BytesIO(base64.b64decode(jpeg))).convert("RGB")
            if im.width > 1280:
                im = im.resize((1280, round(im.height * 1280 / im.width)))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=62)
            return base64.b64encode(buf.getvalue()).decode(), mode
        except Exception as exc:
            self.log("err", f"screen: {exc}")
            return None, None

    async def stop(self) -> None:
        if self.proc and self.proc.returncode is None:
            self.proc.terminate()
        self.busy = False
        self.log("done", "stopped")
        try:
            await self.brain("stop")
        except Exception:
            pass

    # --- tiny loopback HTTP -------------------------------------------------------------
    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            async with asyncio.timeout(5):
                head = await reader.readuntil(b"\r\n\r\n")
            line, *headers = head.decode("latin-1").split("\r\n")
            method, path, _ = line.split(" ", 2)
            fields = {h.split(":", 1)[0].strip().lower(): h.split(":", 1)[1].strip() for h in headers if ":" in h}
            import hmac

            if (
                "origin" in fields
                or not self.token
                or not hmac.compare_digest(fields.get("x-talk-token", ""), self.token)
            ):
                # A browser always sends Origin; no other caller has the token file. Refuse before reading the body.
                writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                await writer.drain()
                return
            length = int(fields.get("content-length", "0") or 0)
            body = json.loads(await reader.readexactly(min(length, 1 << 16)) or b"{}") if length else {}
            if method == "POST" and path == "/say":
                out = await self.say(str(body.get("text", "")))
            elif method == "POST" and path == "/stop":
                await self.stop()
                out = {"ok": True}
            elif path == "/health":
                out = {"ok": True, "model": self.model, "busy": self.busy}
            else:
                out = {"ok": False, "error": "not found"}
            data = json.dumps(out).encode()
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n"
                b"Connection: close\r\n\r\n" % len(data) + data
            )
            await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()


async def watch_parent() -> None:
    if WINDOWS:  # a parent's id stays after it ended: wait on the process itself
        import ctypes

        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x00100000, False, os.getppid())  # SYNCHRONIZE
        if handle:
            await asyncio.to_thread(kernel.WaitForSingleObject, ctypes.c_void_p(handle), 0xFFFFFFFF)
    else:
        parent = os.getppid()
        while os.getppid() == parent:
            await asyncio.sleep(2)
    FLAG.unlink(missing_ok=True)
    os._exit(0)  # the app quit


async def serve(model: str = DEFAULT_MODEL, exit_with_parent: bool = False) -> None:
    talk = Talk(model, new_token())
    if exit_with_parent:
        asyncio.create_task(watch_parent())
    server = await asyncio.start_server(talk.handle, "127.0.0.1", PORT)
    FLAG.parent.mkdir(parents=True, exist_ok=True)
    FLAG.touch()
    await talk.start()  # warm: the first request skips the start-up
    print(f"Terminal Velocity on 127.0.0.1:{PORT} ({model})", flush=True)
    try:
        async with server:
            await server.serve_forever()
    finally:
        FLAG.unlink(missing_ok=True)
        if talk.proc and talk.proc.returncode is None:
            talk.proc.terminate()


def main(model: str | None, exit_with_parent: bool = False) -> int:
    import signal

    signal.signal(signal.SIGTERM, lambda *_: (FLAG.unlink(missing_ok=True), os._exit(0)))
    try:
        asyncio.run(serve(model or DEFAULT_MODEL, exit_with_parent))
    except KeyboardInterrupt:
        pass
    return 0
