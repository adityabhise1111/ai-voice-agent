from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from tests.fakes import InMemoryCancellationToken, ScriptedLLMProvider

from jarvis.contracts import LLMProvider, LLMRequest, Message, Role
from jarvis.contracts.llm import LLMResponse
from jarvis.llm import OpenAICompatProvider


@pytest.fixture(params=["scripted", "openai_compat"])
def llm_provider(request: pytest.FixtureRequest) -> LLMProvider:
    if request.param == "scripted":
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
    fixture = json.loads(
        Path("tests/fixtures/llm/nvidia_text_reply.json").read_text(encoding="utf-8")
    )
    return OpenAICompatProvider(
        base_url="https://integrate.api.nvidia.com/v1",
        api_key="test-key",
        model="nvidia/nemotron-3.5-bolt-e4b",
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=fixture)),
    )


@pytest.mark.contract
async def test_llm_provider_chat_and_caps(llm_provider: LLMProvider) -> None:
    caps = llm_provider.capabilities()
    assert isinstance(caps.supports_tools, bool)
    req = LLMRequest(messages=[Message(role=Role.USER, content="hi")])
    resp = await llm_provider.chat(req, token=InMemoryCancellationToken())
    assert resp.message.content
