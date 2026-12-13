from __future__ import annotations

import asyncio
import ctypes
import ctypes.wintypes as wintypes
import logging
import os
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from jarvis.contracts import WakeEvent

logger = logging.getLogger(__name__)


def _parse_hotkey(combo: str) -> tuple[int, int]:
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


class PushToTalkHotkey:
    """Global push-to-talk hotkey via Win32 RegisterHotKey (V-15)."""

    def __init__(self, hotkey: str = "ctrl+alt+space") -> None:
        self._hotkey = hotkey
        self._thread: threading.Thread | None = None
        self._tid: int | None = None
        self._stop_evt = threading.Event()
        self.registered = False

    def start(
        self,
        loop: asyncio.AbstractEventLoop,
        on_wake: Callable[[WakeEvent], None],
    ) -> bool:
        if os.name != "nt":
            logger.warning("Push-to-talk Win32 RegisterHotKey skipped on non-Windows OS")
            return False

        mods, vk = _parse_hotkey(self._hotkey)
        ready = threading.Event()

        def worker() -> None:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            self._tid = kernel32.GetCurrentThreadId()
            ok = bool(user32.RegisterHotKey(None, 2, mods, vk))
            self.registered = ok
            ready.set()
            if not ok:
                logger.warning("Failed to register PTT hotkey %r", self._hotkey)
                return
            msg = wintypes.MSG()
            WM_HOTKEY = 0x0312
            while not self._stop_evt.is_set():
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                if msg.message == WM_HOTKEY:
                    evt = WakeEvent(source="push_to_talk", score=None, ts=datetime.now(UTC))
                    if loop.is_running():
                        loop.call_soon_threadsafe(on_wake, evt)
            user32.UnregisterHotKey(None, 2)

        self._stop_evt.clear()
        self._thread = threading.Thread(target=worker, daemon=True, name="jarvis-ptt-hotkey")
        self._thread.start()
        ready.wait(timeout=2.0)
        return self.registered

    def stop(self) -> None:
        self._stop_evt.set()
        if os.name == "nt" and self._tid is not None:
            ctypes.windll.user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
