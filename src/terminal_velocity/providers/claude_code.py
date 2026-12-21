"""The Claude Code brain: requests go to the live `claude` session (terminal_velocity.talk), never to a planner here.

This stands in for the planner the server expects, so acting for that session works, but it plans nothing itself.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from .base import ProviderError, StreamTiming

NOT_READY = "Claude Code is not running. Open Settings > Claude Code to check that it is installed and signed in."


class ClaudeCodeProvider:
    supports_images = True
    supports_audio_in = False

    def __init__(self, model: str = ""):
        self.model = model or "claude-haiku-5-5"
        self.name = f"claude-code:{self.model}"
        self.timing = StreamTiming()

    async def stream(self, messages, *, images=(), tools=(), max_tokens: int = 800) -> AsyncIterator[str]:
        raise ProviderError(NOT_READY)
        yield ""  # an async generator, as the protocol asks
