from __future__ import annotations

import struct

import pytest
from tests.fakes import FakeAudioInput, InMemoryCancellationToken

from jarvis.contracts import AudioFrame
from jarvis.voice import EnergyRecorder


def _make_frame(amplitude: int, idx: int) -> AudioFrame:
    samples = [amplitude] * 1280
    pcm = struct.pack("<1280h", *samples)
    return AudioFrame(pcm=pcm, sample_rate=16000, num_samples=1280, monotonic_ts=idx * 0.08)


@pytest.mark.unit
async def test_recorder_endpoints_on_silence_and_preserves_mid_pause() -> None:
    # 5 silence -> 4 speech -> 4 mid-pause (320 ms < 900 ms) -> 4 speech -> 12 silence (960 ms >= 900 ms)
    frames = (
        [_make_frame(10, i) for i in range(5)]
        + [_make_frame(2000, i) for i in range(5, 9)]
        + [_make_frame(10, i) for i in range(9, 13)]
        + [_make_frame(2000, i) for i in range(13, 17)]
        + [_make_frame(10, i) for i in range(17, 35)]
    )
    audio = FakeAudioInput(frames)
    rec = EnergyRecorder(audio, speech_threshold=400.0, pre_roll_frames=3)
    utt = await rec.record_utterance(
        max_seconds=20.0,
        silence_end_ms=900,
        token=InMemoryCancellationToken(),
    )
    assert utt.ended_by == "silence"
    assert utt.duration_s > 1.0


@pytest.mark.unit
async def test_recorder_honors_cancellation() -> None:
    frames = [_make_frame(2000, i) for i in range(20)]
    audio = FakeAudioInput(frames)
    tok = InMemoryCancellationToken()
    tok.cancel("stop")
    rec = EnergyRecorder(audio)
    utt = await rec.record_utterance(max_seconds=20.0, silence_end_ms=900, token=tok)
    assert utt.ended_by == "cancelled"
