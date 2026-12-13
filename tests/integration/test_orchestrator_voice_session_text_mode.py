from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from tests.fakes import FakeOwnerChannel, InMemoryCancellationToken, InMemoryLedger, ScriptedLLMProvider

from jarvis.agent import RuntimeOrchestrator
from jarvis.config import JarvisConfig
from jarvis.contracts import (
    Adapters,
    ExecutionContext,
    LLMResponse,
    Message,
    Outcome,
    OwnerReply,
    PendingAction,
    RiskLevel,
    Role,
    SideEffect,
    TaskContext,
    ToolCall,
    ToolOutput,
    ToolSpec,
    UserRequest,
    compute_content_sha256,
)
from jarvis.safety import RuntimeApprovalManager, RuntimePendingActionStore, RuntimePolicyEngine
from jarvis.tools import RuntimeActionExecutor, RuntimeToolRegistry


@pytest.mark.integration
async def test_orchestrator_approval_readback_contains_recipient_and_text() -> None:
    cfg = JarvisConfig()
    reg = RuntimeToolRegistry()
    pending = RuntimePendingActionStore()
    owner = FakeOwnerChannel(replies=[OwnerReply(text="yes", via="voice")])
    now = datetime.now(UTC)
    pa = PendingAction(
        pending_action_id="pa_1",
        task_id="t1",
        kind="whatsapp_message",
        recipient_id="aditya_bhise",
        recipient_display="Aditya Bhise",
        content="Can we meet at 2 PM?",
        content_sha256=compute_content_sha256("aditya_bhise", "Can we meet at 2 PM?"),
        created_at=now,
        expires_at=now + timedelta(seconds=120),
        state="PREPARED",
    )
    pending.put(pa)

    async def send_h(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        return ToolOutput(data={"sent": True}, committed=True)

    reg.register(
        ToolSpec(
            name="whatsapp_send_prepared",
            description="send",
            parameters={
                "type": "object",
                "properties": {"pending_action_id": {"type": "string"}},
                "required": ["pending_action_id"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L2_COMMIT,
            side_effect=SideEffect.EXTERNAL,
            tier="skill",
            idempotent=False,
            requires_pending_action=True,
            domains=["web.whatsapp.com"],
        ),
        send_h,
    )

    tok = InMemoryCancellationToken()
    exe = RuntimeActionExecutor(
        registry=reg,
        policy=RuntimePolicyEngine.from_file(Path("config/policy.example.toml")),
        approvals=RuntimeApprovalManager(),
    )
    provider = ScriptedLLMProvider(
        [
            LLMResponse(
                message=Message(
                    role=Role.ASSISTANT,
                    tool_calls=[
                        ToolCall(
                            id="c1", name="whatsapp_send_prepared", arguments={"pending_action_id": "pa_1"}
                        )
                    ],
                ),
                finish_reason="tool_calls",
                model="m",
                provider="scripted",
                latency_s=0.01,
            ),
            LLMResponse(
                message=Message(role=Role.ASSISTANT, content="Done."),
                finish_reason="stop",
                model="m",
                provider="scripted",
                latency_s=0.01,
            ),
        ]
    )
    orch = RuntimeOrchestrator(
        config=cfg,
        provider=provider,
        registry=reg,
        executor=exe,
        ectx_factory=lambda c: ExecutionContext(
            task_id="t1",
            tool_call_id=c.id,
            cancel=tok,
            adapters=Adapters(),
            owner=owner,
            ledger=InMemoryLedger(),
            pending=pending,
            config=cfg,
        ),
    )
    req = UserRequest(task_id="t1", text="Send it", source="console", received_at=now)
    res = await orch.handle(
        req,
        TaskContext(
            task_id="t1", request=req, started_at=now, deadline=now + timedelta(seconds=60), cancel=tok
        ),
        owner,
    )
    assert res.outcome == Outcome.VERIFIED
    assert any("Aditya Bhise" in s and "Can we meet at 2 PM?" in s for s in owner.said)
