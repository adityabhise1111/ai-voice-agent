from __future__ import annotations

import asyncio
import sys

from jarvis.contracts import (
    CancellationToken,
    ErrorCode,
    JarvisError,
    OwnerChannel,
    OwnerReply,
)


class ConsoleOwnerChannel(OwnerChannel):
    """Console OwnerChannel for `jarvis text` and approval fallback."""

    async def say(self, text: str, *, token: CancellationToken) -> None:
        token.raise_if_cancelled()
        print(f"Jarvis: {text}", flush=True)

    async def listen_short(self, *, max_seconds: float, token: CancellationToken) -> OwnerReply:
        token.raise_if_cancelled()
        line = await self.read_line("You> ", max_seconds)
        if line is None:
            raise JarvisError(ErrorCode.TIMEOUT, "Console input timed out")
        token.raise_if_cancelled()
        return OwnerReply(text=line, via="console", transcript=None)

    async def read_line(self, prompt: str, timeout_s: float) -> str | None:
        def _read() -> str | None:
            print(prompt, end="", flush=True)
            raw = sys.stdin.readline()
            return raw.strip() if raw else None

        try:
            return await asyncio.wait_for(asyncio.to_thread(_read), timeout=timeout_s)
        except TimeoutError:
            return None
