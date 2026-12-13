from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Literal

from jarvis.contracts import (
    AudioFrame,
    AudioInput,
    CancellationToken,
    Earcon,
    ErrorCode,
    JarvisError,
    OwnerChannel,
    OwnerReply,
    SpeechToText,
    SttHints,
    TextToSpeech,
    Transcript,
    Utterance,
    WakeEvent,
    WakeWordDetector,
)


class FakeAudioInput(AudioInput):
    def __init__(self, frames_list: list[AudioFrame] | None = None) -> None:
        self._frames = list(frames_list or [])
        self._muted = False
        self.started = False
        self.stopped = False

    async def start(self) -> None:
        self.started = True

    async def stop(self) -> None:
        self.stopped = True

    async def frames(self) -> AsyncIterator[AudioFrame]:  # type: ignore[override]
        for frame in self._frames:
            if not self._muted:
                yield frame
            await asyncio.sleep(0)

    def mute(self) -> None:
        self._muted = True

    def unmute(self) -> None:
        self._muted = False

    @property
    def is_muted(self) -> bool:
        return self._muted


class FakeWakeWordDetector(WakeWordDetector):
    def __init__(self, trigger_indices: set[int] | None = None) -> None:
        self._trigger_indices = trigger_indices or set()
        self._idx = 0
        self.resets = 0

    def process(self, frame: AudioFrame) -> WakeEvent | None:
        cur = self._idx
        self._idx += 1
        if cur in self._trigger_indices:
            from datetime import UTC, datetime

            return WakeEvent(source="wake_word", score=0.95, ts=datetime.now(UTC))
        return None

    def reset(self) -> None:
        self.resets += 1


class FakeSTT(SpeechToText):
    def __init__(self, replies: list[Transcript] | None = None) -> None:
        self._replies = list(replies or [])
        self.calls: list[tuple[Utterance, SttHints]] = []

    async def transcribe(self, utt: Utterance, *, hints: SttHints) -> Transcript:
        self.calls.append((utt, hints))
        if self._replies:
            return self._replies.pop(0)
        return Transcript(
            text="hello jarvis",
            language=hints.language,
            avg_logprob=-0.2,
            no_speech_prob=0.05,
            duration_s=utt.duration_s,
            latency_s=0.05,
            provider="fake_stt",
        )


class FakeTTS(TextToSpeech):
    def __init__(self, speak_delay_s: float = 0.0) -> None:
        self.spoken: list[str] = []
        self.stop_calls = 0
        self._stop_event = asyncio.Event()
        self._speak_delay_s = speak_delay_s

    async def speak(self, text: str, *, token: CancellationToken) -> None:
        self._stop_event.clear()
        token.raise_if_cancelled()
        self.spoken.append(text)
        if self._speak_delay_s > 0:
            for _ in range(10):
                if token.cancelled or self._stop_event.is_set():
                    raise JarvisError(ErrorCode.CANCELLED, "TTS stopped")
                await asyncio.sleep(self._speak_delay_s / 10)

    def stop(self) -> None:
        self.stop_calls += 1
        self._stop_event.set()


class FakeEarcon(Earcon):
    def __init__(self) -> None:
        self.played: list[str] = []

    def play(self, kind: Literal["wake", "listening", "done", "error", "stopped"]) -> None:
        self.played.append(kind)


class FakeOwnerChannel(OwnerChannel):
    def __init__(self, replies: list[OwnerReply | Exception] | None = None) -> None:
        self._replies = list(replies or [])
        self.said: list[str] = []
        self.lines: list[str | None] = []

    async def say(self, text: str, *, token: CancellationToken) -> None:
        token.raise_if_cancelled()
        self.said.append(text)

    async def listen_short(self, *, max_seconds: float, token: CancellationToken) -> OwnerReply:
        token.raise_if_cancelled()
        if not self._replies:
            raise JarvisError(ErrorCode.TIMEOUT, "No scripted owner reply")
        item = self._replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def read_line(self, prompt: str, timeout_s: float) -> str | None:
        if self.lines:
            return self.lines.pop(0)
        return None
