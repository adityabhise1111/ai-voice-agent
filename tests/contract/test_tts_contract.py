from __future__ import annotations

import asyncio

import pytest
from tests.fakes import FakeTTS, InMemoryCancellationToken

from jarvis.contracts import JarvisError, TextToSpeech


@pytest.fixture
def tts() -> TextToSpeech:
    return FakeTTS(speak_delay_s=0.2)


@pytest.mark.contract
async def test_tts_speak_and_stop(tts: TextToSpeech) -> None:
    tok = InMemoryCancellationToken()
    task = asyncio.create_task(tts.speak("Hello owner", token=tok))
    await asyncio.sleep(0.03)
    tts.stop()
    with pytest.raises(JarvisError):
        await task
