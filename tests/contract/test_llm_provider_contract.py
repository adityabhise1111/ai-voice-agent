from __future__ import annotations

import pytest
from tests.fakes import InMemoryCancellationToken, ScriptedLLMProvider

from jarvis.contracts import LLMProvider, LLMRequest, Message, Role
from jarvis.contracts.llm import LLMResponse


@pytest.fixture
def llm_provider() -> LLMProvider:
    return ScriptedLLMProvider(
        responses=[
            LLMResponse(
                message=Message(role=Role.ASSISTANT, content="Hello!"),
                finish_reason="stop",
                model="test-model",
                provider="scripted",
                latency_s=0.01,
            )
        ]
    )


@pytest.mark.contract
async def test_llm_provider_chat_and_caps(llm_provider: LLMProvider) -> None:
    caps = llm_provider.capabilities()
    assert isinstance(caps.supports_tools, bool)
    req = LLMRequest(messages=[Message(role=Role.USER, content="hi")])
    resp = await llm_provider.chat(req, token=InMemoryCancellationToken())
    assert resp.message.content == "Hello!"
