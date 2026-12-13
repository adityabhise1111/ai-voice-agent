from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest

from jarvis.contracts import ErrorCode, JarvisError
from jarvis.safety import RuntimeCancellationToken, RuntimeKillSwitch
from jarvis.safety.killswitch import _parse_win32_hotkey


@pytest.mark.unit
def test_parse_win32_hotkey_variants() -> None:
    mods, vk = _parse_win32_hotkey("ctrl+alt+q")
    assert mods & 0x0002 and mods & 0x0001 and vk == ord("Q")
    mods2, vk2 = _parse_win32_hotkey("shift+win+space")
    assert mods2 & 0x0004 and mods2 & 0x0008 and vk2 == 0x20
    with pytest.raises(ValueError):
        _parse_win32_hotkey("ctrl+alt")
    with pytest.raises(ValueError):
        _parse_win32_hotkey("ctrl+unknownkey")


@pytest.mark.unit
async def test_killswitch_hotkey_registration_and_unbind(tmp_path: Path) -> None:
    ks = RuntimeKillSwitch(
        kill_hotkey="ctrl+alt+q",
        stop_file=tmp_path / "STOP",
        console_only=False,
        poll_interval_s=0.1,
    )
    tok = RuntimeCancellationToken()
    ks.bind_task(tok)
    assert ks.active_token() is tok
    await ks.start()
    try:
        ks.trip("voice")
        assert tok.cancelled is True
        ks.unbind_task()
        assert ks.active_token() is None
    finally:
        await ks.stop()


@pytest.mark.unit
async def test_killswitch_stop_file_latency_and_callbacks(tmp_path: Path) -> None:
    stop_file = tmp_path / "STOP"
    ks = RuntimeKillSwitch(stop_file=stop_file, console_only=True, poll_interval_s=0.05)
    tok = RuntimeCancellationToken()
    ks.bind_task(tok)

    stopped_cbs: list[str] = []
    tok.on_cancel(lambda: stopped_cbs.append("token_cb"))
    ks.register_stop_callback(lambda: stopped_cbs.append("ks_cb"))

    await ks.start()
    try:
        t0 = time.perf_counter()
        stop_file.write_text("stop\n", encoding="utf-8")
        while not tok.cancelled and (time.perf_counter() - t0) < 2.0:
            await asyncio.sleep(0.02)
        dt = time.perf_counter() - t0
        assert tok.cancelled is True
        assert dt < 1.0
        assert stopped_cbs == ["token_cb", "ks_cb"]
        assert not stop_file.exists()
        with pytest.raises(JarvisError) as exc_info:
            tok.raise_if_cancelled()
        assert exc_info.value.code == ErrorCode.CANCELLED
    finally:
        await ks.stop()
