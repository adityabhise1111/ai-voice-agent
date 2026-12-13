from __future__ import annotations

import asyncio
import sys
import threading
import time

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
        if sys.platform == "win32" and hasattr(sys.stdin, "isatty") and sys.stdin.isatty():
            return await self._read_line_win32(prompt, timeout_s)

        def _read() -> str | None:
            print(prompt, end="", flush=True)
            raw = sys.stdin.readline()
            return raw.strip() if raw else None

        try:
            return await asyncio.wait_for(asyncio.to_thread(_read), timeout=timeout_s)
        except TimeoutError:
            print(flush=True)
            return None

    async def _read_line_win32(self, prompt: str, timeout_s: float) -> str | None:
        import msvcrt

        stop_event = threading.Event()

        def _poll() -> str | None:
            print(prompt, end="", flush=True)
            buf: list[str] = []
            while not stop_event.is_set():
                if msvcrt.kbhit():
                    ch = msvcrt.getwch()
                    if ch in ("\r", "\n"):
                        print(flush=True)
                        return "".join(buf).strip()
                    if ch == "\x03":
                        print(flush=True)
                        raise KeyboardInterrupt
                    if ch in ("\x08", "\x7f"):
                        if buf:
                            buf.pop()
                            print("\b \b", end="", flush=True)
                    elif ch in ("\x00", "\xe0"):
                        if msvcrt.kbhit():
                            msvcrt.getwch()
                    else:
                        buf.append(ch)
                        print(ch, end="", flush=True)
                else:
                    time.sleep(0.03)
            print(flush=True)
            return None

        try:
            return await asyncio.wait_for(asyncio.to_thread(_poll), timeout=timeout_s)
        except (TimeoutError, asyncio.CancelledError):
            stop_event.set()
            return None
        finally:
            stop_event.set()
