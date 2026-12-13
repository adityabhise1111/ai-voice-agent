from __future__ import annotations

import asyncio
import contextlib
import ctypes
import ctypes.wintypes as wintypes
import logging
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from jarvis.contracts import CancellationToken, ErrorCode, JarvisError, KillSwitch

logger = logging.getLogger(__name__)


class KillSwitchUnavailable(RuntimeError):
    """Raised when the global kill-switch hotkey cannot be registered."""


class RuntimeCancellationToken(CancellationToken):
    """Thread-safe, idempotent CancellationToken with one-shot callbacks."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancelled = False
        self._reason: str | None = None
        self._callbacks: list[Callable[[], None]] = []

    @property
    def cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    @property
    def reason(self) -> str | None:
        with self._lock:
            return self._reason

    def cancel(self, reason: str) -> None:
        with self._lock:
            if self._cancelled:
                return
            self._cancelled = True
            self._reason = reason
            cbs = list(self._callbacks)
            self._callbacks.clear()
        for cb in cbs:
            try:
                cb()
            except Exception as exc:
                logger.warning("Cancellation callback failed: %s", exc)

    def raise_if_cancelled(self) -> None:
        with self._lock:
            if self._cancelled:
                raise JarvisError(ErrorCode.CANCELLED, self._reason or "Cancelled")

    def on_cancel(self, cb: Callable[[], None]) -> None:
        run_now = False
        with self._lock:
            if self._cancelled:
                run_now = True
            else:
                self._callbacks.append(cb)
        if run_now:
            cb()


def _parse_win32_hotkey(combo: str) -> tuple[int, int]:
    """Parse 'ctrl+alt+q' into (modifiers, vk_code) for Win32 RegisterHotKey."""
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    mods = 0x4000  # MOD_NOREPEAT
    vk: int | None = None
    for part in parts:
        if part in {"ctrl", "control"}:
            mods |= 0x0002
        elif part == "alt":
            mods |= 0x0001
        elif part == "shift":
            mods |= 0x0004
        elif part in {"win", "super"}:
            mods |= 0x0008
        elif part == "space":
            vk = 0x20
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        else:
            raise ValueError(f"Unsupported hotkey token: {part!r}")
    if vk is None:
        raise ValueError(f"No primary key in hotkey: {combo!r}")
    return mods, vk


class RuntimeKillSwitch(KillSwitch):
    """Global kill switch backed by Win32 RegisterHotKey + state/STOP file poller."""

    def __init__(
        self,
        *,
        kill_hotkey: str = "ctrl+alt+q",
        stop_file: Path | str = Path("state/STOP"),
        console_only: bool = False,
        poll_interval_s: float = 0.15,
    ) -> None:
        self._kill_hotkey = kill_hotkey
        self._stop_file = Path(stop_file)
        self._console_only = console_only
        self._poll_interval_s = poll_interval_s

        self._lock = threading.Lock()
        self._token: CancellationToken | None = None
        self._stop_callbacks: list[Callable[[], None]] = []
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event = threading.Event()
        self._hotkey_thread: threading.Thread | None = None
        self._hotkey_tid: int | None = None
        self._poller_task: asyncio.Task[None] | None = None

    def register_stop_callback(self, cb: Callable[[], None]) -> None:
        with self._lock:
            self._stop_callbacks.append(cb)

    def bind_task(self, token: CancellationToken) -> None:
        with self._lock:
            self._token = token

    def unbind_task(self) -> None:
        with self._lock:
            self._token = None

    def active_token(self) -> CancellationToken | None:
        with self._lock:
            return self._token

    def trip(self, source: Literal["hotkey", "cli", "voice"]) -> None:
        with self._lock:
            tok = self._token
            cbs = list(self._stop_callbacks)
        if tok is not None:
            tok.cancel(f"killswitch:{source}")
        for cb in cbs:
            try:
                cb()
            except Exception as exc:
                logger.warning("KillSwitch stop callback failed: %s", exc)
        if self._stop_file.exists():
            with contextlib.suppress(OSError):
                self._stop_file.unlink()

    def _start_hotkey_thread(self) -> None:
        if os.name != "nt":
            if not self._console_only:
                raise KillSwitchUnavailable("Win32 RegisterHotKey is only supported on Windows")
            return

        mods, vk = _parse_win32_hotkey(self._kill_hotkey)
        ready = threading.Event()
        reg_error: list[str] = []

        def worker() -> None:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            self._hotkey_tid = kernel32.GetCurrentThreadId()
            ok = bool(user32.RegisterHotKey(None, 1, mods, vk))
            if not ok:
                err = ctypes.get_last_error()
                reg_error.append(f"RegisterHotKey({self._kill_hotkey}) failed (err={err})")
                ready.set()
                return
            ready.set()
            msg = wintypes.MSG()
            WM_HOTKEY = 0x0312
            while not self._stop_event.is_set():
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                if msg.message == WM_HOTKEY:
                    if self._loop is not None and self._loop.is_running():
                        self._loop.call_soon_threadsafe(self.trip, "hotkey")
                    else:
                        self.trip("hotkey")
            user32.UnregisterHotKey(None, 1)

        self._hotkey_thread = threading.Thread(target=worker, daemon=True, name="jarvis-kill-hotkey")
        self._hotkey_thread.start()
        ready.wait(timeout=2.0)
        if reg_error and not self._console_only:
            raise KillSwitchUnavailable(reg_error[0])

    async def _poll_stop_file(self) -> None:
        while not self._stop_event.is_set():
            if self._stop_file.exists():
                self.trip("cli")
            await asyncio.sleep(self._poll_interval_s)

    async def start(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        self._loop = loop or asyncio.get_running_loop()
        self._stop_event.clear()
        if not self._console_only:
            self._start_hotkey_thread()
        if self._poller_task is None:
            self._poller_task = asyncio.create_task(self._poll_stop_file())

    async def stop(self) -> None:
        self._stop_event.set()
        if os.name == "nt" and self._hotkey_tid is not None:
            WM_QUIT = 0x0012
            ctypes.windll.user32.PostThreadMessageW(self._hotkey_tid, WM_QUIT, 0, 0)
        if self._hotkey_thread is not None:
            self._hotkey_thread.join(timeout=1.0)
            self._hotkey_thread = None
        if self._poller_task is not None:
            self._poller_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._poller_task
            self._poller_task = None
