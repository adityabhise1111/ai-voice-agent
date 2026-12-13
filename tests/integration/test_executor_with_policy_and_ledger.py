from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from tests.fakes import FakeOwnerChannel, InMemoryCancellationToken

from jarvis.config import JarvisConfig
from jarvis.contracts import (
    Adapters,
    ExecutionContext,
    Outcome,
    OwnerReply,
    PendingAction,
    RiskLevel,
    SideEffect,
    TaskContext,
    ToolCall,
    ToolOutput,
    ToolSpec,
    UserRequest,
    compute_content_sha256,
)
from jarvis.observability import AuditWriter
from jarvis.safety import (
    JsonlActionLedger,
    RuntimeApprovalManager,
    RuntimePendingActionStore,
    RuntimePolicyEngine,
)
from jarvis.tools import RuntimeActionExecutor, RuntimeToolRegistry


@pytest.mark.integration
async def test_executor_with_real_policy_ledger_and_audit(tmp_path: Path) -> None:
    reg = RuntimeToolRegistry()

    async def handler(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        return ToolOutput(data={"ok": True}, committed=True)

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
        handler,
    )

    audit_path = tmp_path / "audit.jsonl"
    audit = AuditWriter(audit_path, run_id="run_int")
    ledger = JsonlActionLedger(tmp_path / "ledger.jsonl")
    pending = RuntimePendingActionStore()
    owner = FakeOwnerChannel(replies=[OwnerReply(text="yes", via="voice")])

    now = datetime.now(UTC)
    pa = PendingAction(
        pending_action_id="pa_int",
        task_id="t_int",
        kind="whatsapp_message",
        recipient_id="aditya",
        recipient_display="Aditya",
        content="Hi Aditya",
        content_sha256=compute_content_sha256("aditya", "Hi Aditya"),
        created_at=now,
        expires_at=now + timedelta(seconds=120),
        state="PREPARED",
    )
    pending.put(pa)

    exe = RuntimeActionExecutor(
        registry=reg,
        policy=RuntimePolicyEngine.from_file(Path("config/policy.example.toml")),
        approvals=RuntimeApprovalManager(),
        audit=audit,
    )
    tok = InMemoryCancellationToken()
    tctx = TaskContext(
        task_id="t_int",
        request=UserRequest(task_id="t_int", text="hi", source="console", received_at=now),
        started_at=now,
        deadline=now + timedelta(seconds=60),
        cancel=tok,
    )
    res = await exe.execute(
        ToolCall(id="call_1", name="whatsapp_send_prepared", arguments={"pending_action_id": "pa_int"}),
        tctx,
        lambda c: ExecutionContext(
            task_id="t_int",
            tool_call_id=c.id,
            cancel=tok,
            adapters=Adapters(),
            owner=owner,
            ledger=ledger,
            pending=pending,
            config=JarvisConfig(),
        ),
    )
    assert res.ok and res.outcome == Outcome.VERIFIED

    events = [json.loads(ln)["kind"] for ln in audit_path.read_text(encoding="utf-8").splitlines()]
    assert events == ["tool_call", "policy", "approval_request", "approval_decision", "ledger", "ledger"]
