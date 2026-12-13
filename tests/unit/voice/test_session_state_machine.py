from __future__ import annotations

from datetime import UTC, datetime

import pytest
from tests.fakes import (
    FakeAudioInput,
    FakeEarcon,
    FakeKillSwitch,
    FakeSTT,
    FakeTTS,
    InMemoryCancellationToken,
)

from jarvis.contracts import (
    CancellationToken,
    Transcript,
    UserRequest,
    Utterance,
    VoiceState,
    WakeEvent,
)
from jarvis.voice import VoiceSession


class _FakeRecorder:
    def __init__(self, utt: Utterance) -> None:
        self._utt = utt

    async def record_utterance(
        self, *, max_seconds: float, silence_end_ms: int, token: CancellationToken
    ) -> Utterance:
        return self._utt


@pytest.mark.unit
async def test_voice_session_happy_path_and_half_duplex() -> None:
    audio = FakeAudioInput()
    stt = FakeSTT(
        [
            Transcript(
                text="Message Aditya",
                duration_s=1.0,
                latency_s=0.05,
                provider="fake",
            )
        ]
    )
    earcon = FakeEarcon()
    ks = FakeKillSwitch()
    seen_muted_during_say: list[bool] = []

    class _CheckingTTS(FakeTTS):
        async def speak(self, text: str, *, token: CancellationToken) -> None:
            seen_muted_during_say.append(audio.is_muted)
            await super().speak(text, token=token)

    tts2 = _CheckingTTS()
    sess = VoiceSession(
        audio=audio,
        recorder=_FakeRecorder(Utterance(pcm=b"\x01\x00" * 1600, duration_s=0.1, ended_by="silence")),
        stt=stt,
        tts=tts2,
        earcon=earcon,
        kill_switch=ks,
        token_factory=InMemoryCancellationToken,
        half_duplex_guard_ms=0,
    )

    async def on_req(req: UserRequest, tok: CancellationToken) -> str:
        assert req.text == "Message Aditya"
        return "Done."

    await sess.handle_wake_once(WakeEvent(source="push_to_talk", score=None, ts=datetime.now(UTC)), on_req)
    assert sess.state == VoiceState.IDLE
    assert seen_muted_during_say == [True]
    assert audio.is_muted is False
    assert tts2.spoken == ["Done."]
    assert earcon.played == ["wake", "done"]


@pytest.mark.unit
async def test_voice_session_empty_transcript_and_stop_phrase() -> None:
    audio = FakeAudioInput()
    tts = FakeTTS()
    ks = FakeKillSwitch()
    sess = VoiceSession(
        audio=audio,
        recorder=_FakeRecorder(Utterance(pcm=b"", duration_s=0.0, ended_by="silence")),
        stt=FakeSTT([Transcript(text="", duration_s=0.0, latency_s=0.01, provider="fake")]),
        tts=tts,
        earcon=FakeEarcon(),
        kill_switch=ks,
        token_factory=InMemoryCancellationToken,
        half_duplex_guard_ms=0,
    )

    async def never_called(req: UserRequest, tok: CancellationToken) -> str:
        raise AssertionError("Should not run")

    await sess.handle_wake_once(
        WakeEvent(source="push_to_talk", score=None, ts=datetime.now(UTC)), never_called
    )
    assert tts.spoken == ["I didn't catch that."]

    sess2 = VoiceSession(
        audio=audio,
        recorder=_FakeRecorder(Utterance(pcm=b"\x01\x00" * 100, duration_s=0.1, ended_by="silence")),
        stt=FakeSTT([Transcript(text="Jarvis, stop!", duration_s=0.5, latency_s=0.01, provider="fake")]),
        tts=FakeTTS(),
        earcon=FakeEarcon(),
        kill_switch=ks,
        token_factory=InMemoryCancellationToken,
        half_duplex_guard_ms=0,
    )
    await sess2.handle_wake_once(
        WakeEvent(source="push_to_talk", score=None, ts=datetime.now(UTC)), never_called
    )
    assert ks.trips == ["voice"]
