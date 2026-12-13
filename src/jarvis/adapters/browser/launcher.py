from __future__ import annotations

import asyncio
import os
import socket
import subprocess
from pathlib import Path

from jarvis.contracts import BrowserLauncher, BrowserTarget, CancellationToken, ErrorCode, JarvisError


def find_browser_binary(configured: str = "") -> str:
    if configured:
        p = Path(configured)
        if p.exists():
            return str(p)
        raise JarvisError(ErrorCode.ADAPTER_UNAVAILABLE, f"Configured browser not found: {configured}")

    candidates = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        / "BraveSoftware/Brave-Browser/Application/brave.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        / "BraveSoftware/Brave-Browser/Application/brave.exe",
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "BraveSoftware/Brave-Browser/Application/brave.exe",
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    raise JarvisError(ErrorCode.ADAPTER_UNAVAILABLE, "Chrome or Brave executable not found")


class ChromeBrowserLauncher(BrowserLauncher):
    """Launches visible Chromium with dedicated Jarvis profile and loopback CDP (V-01)."""

    def __init__(self, *, host: str = "127.0.0.1", session: str = "jarvis") -> None:
        self._host = host
        self._session = session

    async def is_alive(self, port: int) -> bool:
        def _probe() -> bool:
            try:
                with socket.create_connection((self._host, port), timeout=0.5):
                    return True
            except OSError:
                return False

        return await asyncio.to_thread(_probe)

    async def ensure_running(
        self,
        *,
        binary: str | None,
        profile_dir: str,
        port: int,
        token: CancellationToken,
    ) -> BrowserTarget:
        token.raise_if_cancelled()
        if await self.is_alive(port):
            return BrowserTarget(cdp_host=self._host, cdp_port=port, session=self._session)

        exe = find_browser_binary(binary or "")
        prof = Path(profile_dir).resolve()
        prof.mkdir(parents=True, exist_ok=True)

        args = [
            exe,
            f"--user-data-dir={prof}",
            f"--remote-debugging-port={port}",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        creationflags = 0
        if os.name == "nt":
            creationflags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP

        proc = subprocess.Popen(
            args,
            creationflags=creationflags,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )

        for _ in range(30):
            token.raise_if_cancelled()
            if await self.is_alive(port):
                return BrowserTarget(cdp_host=self._host, cdp_port=port, session=self._session)
            if proc.poll() is not None:
                raise JarvisError(
                    ErrorCode.BROWSER_NOT_CONNECTED,
                    "Jarvis browser exited immediately (profile may already be open without CDP). "
                    "Close the Jarvis browser window and try again.",
                )
            await asyncio.sleep(0.5)

        raise JarvisError(
            ErrorCode.BROWSER_NOT_CONNECTED,
            f"Timed out waiting for CDP port {port} to open",
        )

    async def stop(self, port: int) -> None:
        # Explicit stop only; never called on normal Jarvis exit.
        return
