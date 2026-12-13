from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from jarvis.contracts.safety import CancellationToken


class AudioFrame(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    pcm: bytes
    sample_rate: int = 16000
    num_samples: int
    monotonic_ts: float


class WakeEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source: Literal["wake_word", "push_to_talk", "console"]
    score: float | None = None
    ts: datetime


class Utterance(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    pcm: bytes
    duration_s: float
    ended_by: Literal["silence", "max_length", "cancelled"]


class Transcript(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    language: str | None = None
    avg_logprob: float | None = None
    no_speech_prob: float | None = None
    duration_s: float
    latency_s: float
    provider: str


class SttHints(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    names: list[str] = Field(default_factory=list)
    language: str | None = "en"


class VoiceState(StrEnum):
    IDLE = "IDLE"
    CAPTURING = "CAPTURING"
    TRANSCRIBING = "TRANSCRIBING"
    THINKING = "THINKING"
    EXECUTING = "EXECUTING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    CAPTURING_REPLY = "CAPTURING_REPLY"
    SPEAKING = "SPEAKING"


class OwnerReply(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    via: Literal["voice", "console"]
    transcript: Transcript | None = None


@runtime_checkable
class AudioInput(Protocol):
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    def frames(self) -> AsyncIterator[AudioFrame]: ...
    def mute(self) -> None: ...
    def unmute(self) -> None: ...


@runtime_checkable
class WakeWordDetector(Protocol):
    def process(self, frame: AudioFrame) -> WakeEvent | None: ...
    def reset(self) -> None: ...


@runtime_checkable
class Recorder(Protocol):
    async def record_utterance(
        self,
        *,
        max_seconds: float,
        silence_end_ms: int,
        token: CancellationToken,
    ) -> Utterance: ...


@runtime_checkable
class SpeechToText(Protocol):
    async def transcribe(self, utt: Utterance, *, hints: SttHints) -> Transcript: ...


@runtime_checkable
class TextToSpeech(Protocol):
    async def speak(self, text: str, *, token: CancellationToken) -> None: ...
    def stop(self) -> None: ...


@runtime_checkable
class Earcon(Protocol):
    def play(self, kind: Literal["wake", "listening", "done", "error", "stopped"]) -> None: ...


@runtime_checkable
class OwnerChannel(Protocol):
    """The ONLY source of owner intent. Approvals must come from here."""

    async def say(self, text: str, *, token: CancellationToken) -> None: ...
    async def listen_short(self, *, max_seconds: float, token: CancellationToken) -> OwnerReply: ...
    async def read_line(self, prompt: str, timeout_s: float) -> str | None: ...
