from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from tests.fakes import (
    FakeBrowserAdapter,
    FakeBrowserState,
    FakeOwnerChannel,
    InMemoryCancellationToken,
    ScriptedLLMProvider,
)

from jarvis.app import JarvisApp
from jarvis.config import JarvisConfig
from jarvis.contracts import (
    LLMResponse,
    Message,
    Outcome,
    OwnerReply,
    RefInfo,
    Role,
    TaskContext,
    ToolCall,
    UserRequest,
)


@pytest.mark.integration
async def test_e2e_poc_app_composition_with_fakes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_KEY", "sk-e2e-test")
    cfg = JarvisConfig()
    cfg.general.log_dir = str(tmp_path / "logs")
    cfg.general.audit_log = str(tmp_path / "audit.jsonl")
    cfg.general.ledger_path = str(tmp_path / "ledger.jsonl")
    cfg.llm.api_key_env = "TEST_KEY"

    app = JarvisApp(cfg, console_only=True)
    assert {
        "whatsapp_prepare_message",
        "whatsapp_send_prepared",
        "whatsapp_cancel_prepared",
        "browser_search",
        "browser_open",
    }.issubset(set(app.registry.names()))

    states = {
        "idle": FakeBrowserState(
            url="https://web.whatsapp.com/",
            snapshot_text='- textbox "Search input textbox"',
            refs={"e1": RefInfo(ref="e1", role="textbox", name="Search input textbox")},
            on={("fill", "Search input textbox"): "results"},
        ),
        "results": FakeBrowserState(
            url="https://web.whatsapp.com/",
            snapshot_text='- button "Aditya Bhise"',
            refs={
                "e1": RefInfo(ref="e1", role="textbox", name="Search input textbox"),
                "e2": RefInfo(ref="e2", role="button", name="Aditya Bhise", value="individual chat"),
            },
            on={("click", "Aditya Bhise"): "open"},
        ),
        "open": FakeBrowserState(
            url="https://web.whatsapp.com/",
            snapshot_text='- heading "Aditya Bhise"',
            refs={
                "e10": RefInfo(ref="e10", role="heading", name="Aditya Bhise", value="Aditya Bhise"),
                "e11": RefInfo(ref="e11", role="textbox", name="Type a message", value=""),
                "e12": RefInfo(ref="e12", role="button", name="Send"),
            },
            on={("click", "Send"): "sent"},
        ),
        "sent": FakeBrowserState(
            url="https://web.whatsapp.com/",
            snapshot_text='- heading "Aditya Bhise"\n- Meeting at 2 PM?',
            refs={
                "e10": RefInfo(ref="e10", role="heading", name="Aditya Bhise", value="Aditya Bhise"),
                "e11": RefInfo(ref="e11", role="textbox", name="Type a message", value=""),
                "e12": RefInfo(ref="e12", role="button", name="Send"),
            },
        ),
    }
    app.adapters.browser = FakeBrowserAdapter(states=states, initial_state="idle")
    app.owner = FakeOwnerChannel(replies=[OwnerReply(text="yes", via="voice")])

    class _LLM(ScriptedLLMProvider):
        async def chat(self, req: Any, *, token: Any) -> LLMResponse:
            last = req.messages[-1]
            if last.role == Role.USER:
                return LLMResponse(
                    message=Message(
                        role=Role.ASSISTANT,
                        tool_calls=[
                            ToolCall(
                                id="c1",
                                name="whatsapp_prepare_message",
                                arguments={"contact_query": "Aditya Bhise", "message": "Meeting at 2 PM?"},
                            )
                        ],
                    ),
                    finish_reason="tool_calls",
                    model="m",
                    provider="s",
                    latency_s=0.01,
                )
            if last.role == Role.TOOL and last.name == "whatsapp_prepare_message":
                pa_id = json.loads(last.content or "{}")["data"]["pending_action_id"]
                return LLMResponse(
                    message=Message(
                        role=Role.ASSISTANT,
                        tool_calls=[
                            ToolCall(
                                id="c2",
                                name="whatsapp_send_prepared",
                                arguments={"pending_action_id": pa_id},
                            )
                        ],
                    ),
                    finish_reason="tool_calls",
                    model="m",
                    provider="s",
                    latency_s=0.01,
                )
            return LLMResponse(
                message=Message(role=Role.ASSISTANT, content="Done."),
                finish_reason="stop",
                model="m",
                provider="s",
                latency_s=0.01,
            )

    app.orchestrator._provider = _LLM([])
    tok = InMemoryCancellationToken()
    now = datetime.now(UTC)
    req = UserRequest(
        task_id="t_e2e", text="Message Aditya Bhise Meeting at 2 PM?", source="voice", received_at=now
    )
    res = await app.orchestrator.handle(
        req,
        TaskContext(
            task_id="t_e2e", request=req, started_at=now, deadline=now + timedelta(seconds=60), cancel=tok
        ),
        app.owner,
    )
    assert res.outcome == Outcome.VERIFIED
    assert "appears in the conversation" in res.spoken_summary

    # Verify audit log reconstructs run without exposing message body
    audit_raw = Path(cfg.general.audit_log).read_text(encoding="utf-8")
    assert "approval_request" in audit_raw
    assert "verification" in audit_raw
    assert "Meeting at 2 PM?" not in audit_raw
