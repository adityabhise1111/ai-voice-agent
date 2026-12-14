from __future__ import annotations

import asyncio
import time
from typing import Any

from jarvis.contracts import SpeechToText, SttHints, Transcript, Utterance

LOW_CONFIDENCE_LOGPROB = -1.5
HIGH_NO_SPEECH_PROB = 0.85


class FasterWhisperSTT(SpeechToText):
    """Local faster-whisper STT running in executor with contact-name initial_prompt biasing."""

    def __init__(
        self,
        *,
        model_size: str = "small.en",
        device: str = "cpu",
        compute_type: str = "int8",
    ) -> None:
        self._model_size = model_size
        self._device = device
        self._compute_type = compute_type
        self._model: Any = None

    def warm_up(self) -> None:
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self._model_size,
                device=self._device,
                compute_type=self._compute_type,
            )

    def _transcribe_sync(self, utt: Utterance, hints: SttHints) -> Transcript:
        self.warm_up()
        t0 = time.perf_counter()
        if not utt.pcm:
            return Transcript(
                text="",
                language=hints.language,
                avg_logprob=None,
                no_speech_prob=1.0,
                duration_s=utt.duration_s,
                latency_s=0.0,
                provider="faster_whisper",
            )

        import numpy as np

        audio = np.frombuffer(utt.pcm, dtype=np.int16).astype(np.float32) / 32768.0
        prompt = "Contacts: " + ", ".join(hints.names[:50]) + "." if hints.names else None
        segments_iter, info = self._model.transcribe(
            audio,
            language=hints.language or "en",
            initial_prompt=prompt,
            beam_size=1,
        )
        segments = list(segments_iter)
        text = " ".join(seg.text.strip() for seg in segments).strip()
        avg_lp = sum(seg.avg_logprob for seg in segments) / len(segments) if segments else None
        no_speech = sum(seg.no_speech_prob for seg in segments) / len(segments) if segments else 1.0
        latency_s = round(time.perf_counter() - t0, 3)
        return Transcript(
            text=text,
            language=getattr(info, "language", hints.language),
            avg_logprob=avg_lp,
            no_speech_prob=no_speech,
            duration_s=utt.duration_s,
            latency_s=latency_s,
            provider="faster_whisper",
        )

    async def transcribe(self, utt: Utterance, *, hints: SttHints) -> Transcript:
        return await asyncio.to_thread(self._transcribe_sync, utt, hints)
