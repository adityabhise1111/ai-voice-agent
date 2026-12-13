from __future__ import annotations

import array
import math
from collections import deque
from typing import Literal

from jarvis.contracts import AudioInput, CancellationToken, Recorder, Utterance


def frame_rms(pcm: bytes) -> float:
    """Compute RMS amplitude of 16-bit signed LE PCM."""
    if len(pcm) < 2:
        return 0.0
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - (len(pcm) % 2)])
    if not samples:
        return 0.0
    sq = sum(s * s for s in samples)
    return math.sqrt(sq / len(samples))


class EnergyRecorder(Recorder):
    """Adaptive-noise-floor energy VAD recorder with 300 ms pre-roll."""

    def __init__(
        self,
        audio_input: AudioInput,
        *,
        speech_threshold: float = 450.0,
        pre_roll_frames: int = 4,
    ) -> None:
        self._audio = audio_input
        self._speech_threshold = speech_threshold
        self._pre_roll_frames = pre_roll_frames

    async def record_utterance(
        self,
        *,
        max_seconds: float,
        silence_end_ms: int,
        token: CancellationToken,
    ) -> Utterance:
        pre_roll: deque[bytes] = deque(maxlen=self._pre_roll_frames)
        captured: list[bytes] = []
        speech_started = False
        silence_ms = 0.0
        total_ms = 0.0
        noise_floor = 150.0
        ended_by: Literal["silence", "max_length", "cancelled"] = "max_length"

        async for frame in self._audio.frames():
            if token.cancelled:
                ended_by = "cancelled"
                break

            frame_ms = (frame.num_samples / frame.sample_rate) * 1000.0
            total_ms += frame_ms
            rms = frame_rms(frame.pcm)
            dyn_thresh = max(self._speech_threshold, noise_floor * 2.2)

            if not speech_started:
                pre_roll.append(frame.pcm)
                if rms >= dyn_thresh:
                    speech_started = True
                    captured.extend(pre_roll)
                    silence_ms = 0.0
                else:
                    noise_floor = 0.9 * noise_floor + 0.1 * rms
            else:
                captured.append(frame.pcm)
                if rms >= dyn_thresh:
                    silence_ms = 0.0
                else:
                    silence_ms += frame_ms
                    if silence_ms >= silence_end_ms:
                        ended_by = "silence"
                        break

            if total_ms >= max_seconds * 1000.0:
                ended_by = "max_length"
                break

        pcm_out = b"".join(captured)
        duration_s = round(len(pcm_out) / (16000 * 2), 3)
        return Utterance(pcm=pcm_out, duration_s=duration_s, ended_by=ended_by)
