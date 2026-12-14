from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Protocol

from jarvis.contracts import CancellationToken, ErrorCode, JarvisError


class ProcessResult:
    def __init__(self, returncode: int, stdout: str, stderr: str) -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class ProcessRunner(Protocol):
    async def run(
        self,
        args: list[str],
        *,
        timeout_s: float,
        token: CancellationToken | None = None,
    ) -> ProcessResult: ...


class SubprocessRunner:
    """Runs subprocesses with argument lists (no shell), timeout, and cancellation kill."""

    async def run(
        self,
        args: list[str],
        *,
        timeout_s: float,
        token: CancellationToken | None = None,
    ) -> ProcessResult:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        if token is not None:
            token.on_cancel(lambda: proc.kill() if proc.returncode is None else None)
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
        except TimeoutError as exc:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            raise JarvisError(
                ErrorCode.TIMEOUT,
                f"agent-browser command timed out after {timeout_s}s",
                retryable=True,
            ) from exc

        return ProcessResult(
            returncode=proc.returncode or 0,
            stdout=stdout_b.decode("utf-8", errors="replace").strip(),
            stderr=stderr_b.decode("utf-8", errors="replace").strip(),
        )


def resolve_agent_browser_bin(configured: str = "agent-browser") -> str:
    """Prefer the pinned native binary in node_modules (V-12), else PATH."""
    if os.name == "nt":
        local_exe = Path("node_modules") / "agent-browser" / "bin" / "agent-browser-win32-x64.exe"
        if local_exe.exists():
            return str(local_exe)
    cfg_path = Path(configured)
    if cfg_path.exists():
        return str(cfg_path)
    found = shutil.which(configured)
    if found:
        return found
    raise JarvisError(
        ErrorCode.ADAPTER_UNAVAILABLE,
        f"agent-browser binary not found ({configured!r}). Run `npm install`.",
    )


class CommandRunner:
    """Executes `agent-browser` CLI commands with `--session` and `--json`."""

    def __init__(
        self,
        *,
        binary: str | None = None,
        session: str = "jarvis",
        timeout_s: float = 20.0,
        runner: ProcessRunner | None = None,
    ) -> None:
        self._binary: str | None = binary
        self._session = session
        self._timeout_s = timeout_s
        self._runner: ProcessRunner = runner or SubprocessRunner()

    async def exec_json(
        self,
        subargs: list[str],
        *,
        token: CancellationToken | None = None,
    ) -> tuple[dict[str, Any], float]:
        if token is not None:
            token.raise_if_cancelled()
        if self._binary is None:
            self._binary = resolve_agent_browser_bin()
        cmd = [self._binary, "--session", self._session, *subargs, "--json"]
        t0 = time.perf_counter()
        res = await self._runner.run(cmd, timeout_s=self._timeout_s, token=token)
        dt = round(time.perf_counter() - t0, 4)

        raw = res.stdout or res.stderr
        if not raw:
            raise JarvisError(
                ErrorCode.INTERNAL,
                f"Empty output from agent-browser (rc={res.returncode})",
            )
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise JarvisError(
                ErrorCode.INTERNAL,
                f"Invalid JSON from agent-browser: {raw[:200]}",
            ) from exc

        if not isinstance(parsed, dict):
            raise JarvisError(ErrorCode.INTERNAL, "Unexpected JSON type from agent-browser")
        return parsed, dt
