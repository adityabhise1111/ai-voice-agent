from __future__ import annotations

import json
import logging
from pathlib import Path

import httpx
import pytest
from tests.fakes import InMemoryCancellationToken

from jarvis.contracts import (
    INVALID_JSON_ARG,
    ErrorCode,
    JarvisError,
    LLMRequest,
    LLMToolSpec,
    Message,
    Role,
)
from jarvis.llm import OpenAICompatProvider, capabilities_for_base_url, normalize_messages


@pytest.mark.unit
async def test_openai_compat_tool_call_and_malformed_json() -> None:
    fixture = json.loads(
        Path("tests/fixtures/llm/openrouter_tool_call.json").read_text(encoding="utf-8")
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer sk-secret-12345"
        body = json.loads(request.content)
        assert len(body["tools"]) == 1
        return httpx.Response(200, json=fixture)

    provider = OpenAICompatProvider(
        base_url="https://openrouter.ai/api/v1",
        api_key="sk-secret-12345",
        model="openai/gpt-4o-mini",
        transport=httpx.MockTransport(handler),
    )
    req = LLMRequest(
        messages=[Message(role=Role.USER, content="Message Aditya")],
        tools=[
            LLMToolSpec(
                name="whatsapp_prepare_message",
                description="prepare",
                parameters={"type": "object", "properties": {}, "additionalProperties": False},
            )
        ],
    )
    resp = await provider.chat(req, token=InMemoryCancellationToken())
    assert resp.finish_reason == "tool_calls"
    assert resp.message.tool_calls[0].name == "whatsapp_prepare_message"
    assert resp.message.tool_calls[0].arguments["contact_query"] == "Aditya Bhise"

    # Malformed JSON arguments -> INVALID_JSON_ARG sentinel
    bad_fixture = json.loads(json.dumps(fixture))
    bad_fixture["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = "{bad_json"
    bad_provider = OpenAICompatProvider(
        base_url="https://openrouter.ai/api/v1",
        api_key="sk-secret-12345",
        model="openai/gpt-4o-mini",
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=bad_fixture)),
    )
    resp2 = await bad_provider.chat(req, token=InMemoryCancellationToken())
    assert INVALID_JSON_ARG in resp2.message.tool_calls[0].arguments


@pytest.mark.unit
@pytest.mark.parametrize(
    ("status", "expected_retryable"),
    [(429, True), (503, True), (400, False)],
)
async def test_openai_compat_error_mapping_and_no_secret_in_logs(
    caplog: pytest.LogCaptureFixture, status: int, expected_retryable: bool
) -> None:
    secret = "sk-canary-never-log-me"
    provider = OpenAICompatProvider(
        base_url="https://openrouter.ai/api/v1",
        api_key=secret,
        model="openai/gpt-4o-mini",
        transport=httpx.MockTransport(lambda r: httpx.Response(status, json={"error": "fail"})),
    )
    with caplog.at_level(logging.DEBUG), pytest.raises(JarvisError) as exc_info:
        await provider.chat(
            LLMRequest(messages=[Message(role=Role.USER, content="hi")]),
            token=InMemoryCancellationToken(),
        )
    assert exc_info.value.code == ErrorCode.PROVIDER_ERROR
    assert exc_info.value.retryable is expected_retryable
    assert secret not in caplog.text


@pytest.mark.unit
async def test_openai_compat_timeout_and_nvidia_normalizer() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    p = OpenAICompatProvider(
        base_url="https://integrate.api.nvidia.com/v1",
        api_key="nv-key",
        model="nvidia/nemotron-3.5-bolt-e4b",
        transport=httpx.MockTransport(timeout_handler),
    )
    with pytest.raises(JarvisError) as exc_info:
        await p.chat(
            LLMRequest(messages=[Message(role=Role.USER, content="hi")]),
            token=InMemoryCancellationToken(),
        )
    assert exc_info.value.code == ErrorCode.PROVIDER_ERROR
    assert exc_info.value.retryable is True

    caps = capabilities_for_base_url("https://integrate.api.nvidia.com/v1")
    assert caps.single_system_message_only is True
    merged = normalize_messages(
        [
            Message(role=Role.SYSTEM, content="Sys 1"),
            Message(role=Role.SYSTEM, content="Sys 2"),
            Message(role=Role.USER, content="Hello"),
        ],
        caps,
    )
    assert len(merged) == 2
    assert merged[0].role == Role.SYSTEM
    assert "Sys 1" in (merged[0].content or "") and "Sys 2" in (merged[0].content or "")
