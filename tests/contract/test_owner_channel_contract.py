from __future__ import annotations

import pytest
from tests.fakes import FakeOwnerChannel, InMemoryCancellationToken

from jarvis.contracts import OwnerChannel, OwnerReply


@pytest.fixture
def owner_channel() -> OwnerChannel:
    return FakeOwnerChannel(replies=[OwnerReply(text="yes", via="voice")])


@pytest.mark.contract
async def test_owner_channel_say_and_listen(owner_channel: OwnerChannel) -> None:
    tok = InMemoryCancellationToken()
    await owner_channel.say("Shall I send it?", token=tok)
    reply = await owner_channel.listen_short(max_seconds=5.0, token=tok)
    assert reply.text == "yes"
    assert reply.via == "voice"
