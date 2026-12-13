from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator
from typing import Any

from jarvis.contracts import AudioFrame, AudioInput, ErrorCode, JarvisError

SAMPLE_RATE = 16000
FRAME_SAMPLES = 1280  # 80 ms at 16 kHz


class SoundDeviceAudioInput(AudioInput):
    """16 kHz mono int16 audio capture using sounddevice."""

    def __init__(self, *, device: str | int | None = None) -> None:
        self._device: str | int | None = device if device != "" else None
        self._muted = False
        self._running = False
        self._queue: asyncio.Queue[AudioFrame] = asyncio.Queue(maxsize=256)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stream: Any = None
        self._lock = threading.Lock()

    async def start(self) -> None:
        import sounddevice as sd

        self._loop = asyncio.get_running_loop()
        self._running = True

        def _callback(indata: Any, frames: int, time_info: Any, status: Any) -> None:
            if not self._running or self._muted or self._loop is None:
                return
            pcm = bytes(indata)
            frame = AudioFrame(
                pcm=pcm,
                sample_rate=SAMPLE_RATE,
                num_samples=frames,
                monotonic_ts=float(getattr(time_info, "inputBufferAdcTime", 0.0)),
            )

            def _put() -> None:
                if not self._queue.full():
                    self._queue.put_nowait(frame)

            self._loop.call_soon_threadsafe(_put)

        try:
            self._stream = sd.RawInputStream(
                samplerate=SAMPLE_RATE,
                blocksize=FRAME_SAMPLES,
                device=self._device,
                channels=1,
                dtype="int16",
                callback=_callback,
            )
            self._stream.start()
        except Exception as exc:
            self._running = False
            raise JarvisError(
                ErrorCode.ADAPTER_UNAVAILABLE,
                f"Microphone unavailable ({exc}). Check Windows mic permissions or use `jarvis text`.",
            ) from exc

    async def stop(self) -> None:
        self._running = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None

    async def frames(self) -> AsyncIterator[AudioFrame]:
        while self._running:
            frame = await self._queue.get()
            if not self._muted:
                yield frame

    def mute(self) -> None:
        with self._lock:
            self._muted = True
            while not self._queue.empty():
                try:
                    self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    break

    def unmute(self) -> None:
        with self._lock:
            self._muted = False
