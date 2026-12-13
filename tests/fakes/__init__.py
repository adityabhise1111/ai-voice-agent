from __future__ import annotations

from tests.fakes.browser import FakeBrowserAdapter, FakeBrowserLauncher, FakeBrowserState
from tests.fakes.clock import FakeClock
from tests.fakes.llm import ScriptedLLMProvider
from tests.fakes.safety import (
    FakeKillSwitch,
    InMemoryCancellationToken,
    InMemoryLedger,
    InMemoryPendingActionStore,
)
from tests.fakes.voice import (
    FakeAudioInput,
    FakeEarcon,
    FakeOwnerChannel,
    FakeSTT,
    FakeTTS,
    FakeWakeWordDetector,
)

__all__ = [
    "FakeAudioInput",
    "FakeBrowserAdapter",
    "FakeBrowserLauncher",
    "FakeBrowserState",
    "FakeClock",
    "FakeEarcon",
    "FakeKillSwitch",
    "FakeOwnerChannel",
    "FakeSTT",
    "FakeTTS",
    "FakeWakeWordDetector",
    "InMemoryCancellationToken",
    "InMemoryLedger",
    "InMemoryPendingActionStore",
    "ScriptedLLMProvider",
]
