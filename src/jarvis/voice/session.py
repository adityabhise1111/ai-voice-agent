from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from jarvis.contracts import (
    AudioInput,
    CancellationToken,
    Earcon,
    ErrorCode,
    JarvisError,
    KillSwitch,
    OwnerChannel,
    OwnerReply,
    Recorder,
    SpeechToText,
    SttHints,
    TextToSpeech,
    UserRequest,
    VoiceState,
    WakeEvent,
    new_id,
)
from jarvis.observability import AuditWriter
from jarvis.voice.owner_console import ConsoleOwnerChannel

_STOP_PHRASES = frozenset({"jarvis stop", "stop", "cancel"})


def _is_stop_phrase(text: str) -> bool:
    norm = re.sub(r"[^\w\s]", "", text.lower()).strip()
    return norm in _STOP_PHRASES


class VoiceSession(OwnerChannel):
    """Owns the VoiceState machine, half-duplex audio muting, and OwnerChannel."""

    def __init__(
        self,
        *,
        audio: AudioInput,
        recorder: Recorder,
        stt: SpeechToText,
        tts: TextToSpeech,
        earcon: Earcon,
        kill_switch: KillSwitch,
        hints_provider: Callable[[], SttHints] | None = None,
        token_factory: Callable[[], CancellationToken] | None = None,
        audit: AuditWriter | None = None,
        half_duplex_guard_ms: int = 400,
        max_utterance_seconds: float = 20.0,
        silence_end_ms: int = 900,
        console_fallback: ConsoleOwnerChannel | None = None,
    ) -> None:
        self.state = VoiceState.IDLE
        self._audio = audio
        self._recorder = recorder
        self._stt = stt
        self._tts = tts
        self._earcon = earcon
        self._kill_switch = kill_switch
        self._hints_provider = hints_provider or (lambda: SttHints())
        self._token_factory = token_factory
        self._audit = audit
        self._guard_s = half_duplex_guard_ms / 1000.0
        self._max_utt_s = max_utterance_seconds
        self._silence_end_ms = silence_end_ms
        self._console = console_fallback or ConsoleOwnerChannel()
        self._wake_queue: asyncio.Queue[WakeEvent] = asyncio.Queue()

    def submit_wake(self, event: WakeEvent) -> None:
        if self.state != VoiceState.IDLE:
            return
        self._wake_queue.put_nowait(event)

    async def say(self, text: str, *, token: CancellationToken) -> None:
        prev = self.state
        self.state = VoiceState.SPEAKING
        self._audio.mute()
        try:
            if self._audit is not None:
                self._audit.write("speech", {"text": text})
            await self._tts.speak(text, token=token)
            if self._guard_s > 0:
                await asyncio.sleep(self._guard_s)
        finally:
            self._audio.unmute()
            self.state = prev

    async def listen_short(self, *, max_seconds: float, token: CancellationToken) -> OwnerReply:
        prev = self.state
        self.state = VoiceState.CAPTURING_REPLY
        try:
            self._earcon.play("listening")
            utt = await self._recorder.record_utterance(
                max_seconds=max_seconds,
                silence_end_ms=self._silence_end_ms,
                token=token,
            )
            if utt.ended_by == "cancelled" or token.cancelled:
                raise JarvisError(ErrorCode.CANCELLED, "Cancelled during reply")
            transcript = await self._stt.transcribe(utt, hints=self._hints_provider())
            if _is_stop_phrase(transcript.text):
                self._kill_switch.trip("voice")
                raise JarvisError(ErrorCode.CANCELLED, "Voice stop phrase")
            if not transcript.text.strip():
                raise JarvisError(ErrorCode.TIMEOUT, "Empty reply")
            return OwnerReply(text=transcript.text, via="voice", transcript=transcript)
        finally:
            self.state = prev

    async def read_line(self, prompt: str, timeout_s: float) -> str | None:
        return await self._console.read_line(prompt, timeout_s)

    async def handle_wake_once(
        self,
        event: WakeEvent,
        on_request: Callable[[UserRequest, CancellationToken], Awaitable[str]],
    ) -> None:
        if self.state != VoiceState.IDLE:
            return
        if self._token_factory is None:
            raise RuntimeError("token_factory is required for VoiceSession.handle_wake_once")

        token = self._token_factory()
        self._kill_switch.bind_task(token)
        try:
            if self._audit is not None:
                self._audit.write("wake", {"source": event.source, "score": event.score})
            self._earcon.play("wake")
            self.state = VoiceState.CAPTURING
            utt = await self._recorder.record_utterance(
                max_seconds=self._max_utt_s,
                silence_end_ms=self._silence_end_ms,
                token=token,
            )
            if utt.ended_by == "cancelled" or token.cancelled:
                self._earcon.play("stopped")
                await self.say("Stopped. Nothing was sent.", token=self._token_factory())
                return

            self.state = VoiceState.TRANSCRIBING
            transcript = await self._stt.transcribe(utt, hints=self._hints_provider())
            if self._audit is not None:
                self._audit.write(
                    "transcript",
                    {"text": transcript.text, "latency_s": transcript.latency_s},
                )
            if _is_stop_phrase(transcript.text):
                self._kill_switch.trip("voice")
                self._earcon.play("stopped")
                return
            if not transcript.text.strip():
                await self.say("I didn't catch that.", token=token)
                return

            self.state = VoiceState.THINKING
            req = UserRequest(
                task_id=new_id(),
                text=transcript.text,
                source="voice",
                received_at=datetime.now(UTC),
                transcript=transcript,
            )
            reply_text = await on_request(req, token)
            await self.say(reply_text, token=token)
            self._earcon.play("done")
        except JarvisError as exc:
            if exc.code == ErrorCode.CANCELLED:
                self._earcon.play("stopped")
            else:
                self._earcon.play("error")
        finally:
            self._kill_switch.unbind_task()
            self.state = VoiceState.IDLE

    async def run(
        self,
        on_request: Callable[[UserRequest, CancellationToken], Awaitable[str]],
        *,
        stop_event: asyncio.Event | None = None,
    ) -> None:
        stop_evt = stop_event or asyncio.Event()
        await self._audio.start()
        try:
            while not stop_evt.is_set():
                try:
                    evt = await asyncio.wait_for(self._wake_queue.get(), timeout=0.2)
                except TimeoutError:
                    continue
                await self.handle_wake_once(evt, on_request)
        finally:
            await self._audio.stop()
