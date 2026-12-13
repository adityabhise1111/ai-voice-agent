from __future__ import annotations

from pathlib import Path

import pytest
from tests.fakes import InMemoryCancellationToken

from jarvis.config import load_config
from jarvis.contracts import LLMRequest, LLMToolSpec, Message, Role
from jarvis.llm import create_llm_provider


@pytest.mark.llm_live
async def test_llm_smoke_text_and_tool_call() -> None:
    cfg = load_config(Path("config/config.example.toml"), Path(".env"))
    provider = create_llm_provider(cfg)
    tok = InMemoryCancellationToken()

    r1 = await provider.chat(
        LLMRequest(messages=[Message(role=Role.USER, content="Reply with just the word: ready")]),
        token=tok,
    )
    assert r1.message.content

    dummy_tool = LLMToolSpec(
        name="echo_ping",
        description="Echo a ping string back.",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
    )
    r2 = await provider.chat(
        LLMRequest(
            messages=[Message(role=Role.USER, content="Call echo_ping with text='jarvis'")],
            tools=[dummy_tool],
            tool_choice="required",
        ),
        token=tok,
    )
    assert r2.message.tool_calls
    assert r2.message.tool_calls[0].name == "echo_ping"
