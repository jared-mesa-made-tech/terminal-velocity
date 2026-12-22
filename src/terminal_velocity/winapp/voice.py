"""Hands-free listening: a sentence goes to Claude in the pause after it, while the user is already saying the next one.

The same rules as the Mac app (AppState "Hands-free" and Session.hook_early_send), in one place and with no Windows in
it, so it is tested on any computer. Audio is 24 kHz mono PCM16 and never leaves this computer; only text is sent.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from ..audio.early import EarlyTranscriber
from ..audio.utterance import clean_transcript, heard_speech, is_stop
from ..audio.vad import rms_dbfs
from ..server.session import drop_sent, sounds_finished

RATE = 24_000
VOICE_DB = -32.5  # AppState.hfVoiceLevel 0.35
PAUSE_S = 1.6  # quiet this long ends a recording
LONGEST_S = 55.0
SILENT_S = 20.0  # a recording with no voice is dropped after this long


class Voice:
    """feed() microphone chunks; `send` gets each new piece of what was said, `stop` a spoken "stop"."""

    def __init__(self, stt, send: Callable[[str], Awaitable[None]], stop: Callable[[], Awaitable[None]]):
        self.stt, self.send, self.stop = stt, send, stop
        self.jobs: set[asyncio.Task] = set()
        self.reset()

    def reset(self) -> None:
        self.audio = bytearray()
        self.early = EarlyTranscriber(self.stt, RATE, under_voice_db=8.0, pause_ms=350)
        self.sent: list[str] = [""]  # what of this recording went out already; shared with its own early runs
        self.hooked = None
        self.spoke = False
        self.quiet_s = 0.0

    @property
    def seconds(self) -> float:
        return len(self.audio) / (2 * RATE)

    def feed(self, chunk: bytes) -> None:
        self.audio += chunk
        if rms_dbfs(chunk) >= VOICE_DB:
            self.spoke, self.quiet_s = True, 0.0
        else:
            self.quiet_s += len(chunk) / (2 * RATE)
        self.early.feed(chunk, self.audio)
        self._hook()
        if self.spoke and (self.quiet_s >= PAUSE_S or self.seconds >= LONGEST_S):
            self.finish()
        elif not self.spoke and self.seconds >= SILENT_S:
            self.early.cancel()
            self.reset()

    def _job(self, work) -> None:
        task = asyncio.get_running_loop().create_task(work)
        self.jobs.add(task)
        task.add_done_callback(self.jobs.discard)

    def _hook(self) -> None:
        early, task, sent = self.early, self.early._task, self.sent
        if task is None or task is self.hooked:
            return
        self.hooked = task

        def done(t: asyncio.Task) -> None:
            if t.cancelled() or t.exception() is not None or early._task is not t or not early._valid:
                return  # they went on talking, or the recording ended first and sends it all
            text = clean_transcript(t.result() or "")
            if not sounds_finished(text) or is_stop(text):
                return
            new = drop_sent(text, sent[0])
            if new:
                sent[0] = text
                self._job(self.send(new))

        task.add_done_callback(done)

    def finish(self) -> None:
        """The recording is over: send what has not gone out yet, and listen on with a fresh one."""
        audio, early, sent = bytes(self.audio), self.early, self.sent
        self.reset()
        self._job(self._rest(audio, early, sent))

    async def _rest(self, audio: bytes, early: EarlyTranscriber, sent: list[str]) -> None:
        text = await early.take()
        if text is None:
            text = await self.stt.transcribe(audio, RATE) if heard_speech(audio, RATE) else ""
        text = clean_transcript(text)
        if not text:
            return
        if is_stop(text):
            await self.stop()
            return
        new = drop_sent(text, sent[0])
        if new:
            await self.send(new)
