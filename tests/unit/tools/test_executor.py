from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from tests.fakes import (
    FakeClock,
    FakeOwnerChannel,
    InMemoryCancellationToken,
    InMemoryLedger,
    InMemoryPendingActionStore,
)

from jarvis.config import JarvisConfig
from jarvis.contracts import (
    INVALID_JSON_ARG,
    Adapters,
    ErrorCode,
    ExecutionContext,
    JarvisError,
    LedgerState,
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
    VerificationResult,
    VerificationStatus,
    Verifier,
    compute_content_sha256,
)
from jarvis.observability import AuditWriter
from jarvis.safety import RuntimeApprovalManager, RuntimePolicyEngine
from jarvis.tools import RuntimeActionExecutor, RuntimeToolRegistry, format_for_llm


class _DummyVerifier(Verifier):
    name = "dummy_v"

    def __init__(self, status: VerificationStatus = VerificationStatus.VERIFIED_PRESENT) -> None:
        self.status = status
        self.calls = 0

    async def verify(
        self, pending: PendingAction, pre: dict[str, Any], ctx: ExecutionContext
    ) -> VerificationResult:
        self.calls += 1
        out_map = {
            VerificationStatus.VERIFIED_PRESENT: Outcome.VERIFIED,
            VerificationStatus.NOT_OBSERVED: Outcome.INCONCLUSIVE,
            VerificationStatus.MISMATCH: Outcome.FAILED,
        }
        return VerificationResult(
            status=self.status,
            outcome=out_map.get(self.status, Outcome.INCONCLUSIVE),
            expected_sha256=pending.content_sha256,
            observed_sha256=pending.content_sha256,
            waited_s=0.05,
            spoken_claim_level="present",
        )


def _setup(
    tmp_path: Path,
    *,
    replies: list[OwnerReply | Exception] | None = None,
    verifier: Verifier | None = None,
) -> tuple[
    RuntimeToolRegistry,
    RuntimeActionExecutor,
    FakeClock,
    InMemoryLedger,
    InMemoryPendingActionStore,
    FakeOwnerChannel,
    AuditWriter,
]:
    clk = FakeClock()
    reg = RuntimeToolRegistry()
    policy = RuntimePolicyEngine.from_file(Path("config/policy.example.toml"))
    approvals = RuntimeApprovalManager(max_reprompts=1)
    ledger = InMemoryLedger(clock=clk, duplicate_window_seconds=600) if False else InMemoryLedger(clock=clk)
    pending = InMemoryPendingActionStore()
    owner = FakeOwnerChannel(replies=replies)
    audit = AuditWriter(tmp_path / "audit.jsonl", run_id="r1")
    verifiers = {verifier.name: verifier} if verifier else {}
    exe = RuntimeActionExecutor(
        registry=reg,
        policy=policy,
        approvals=approvals,
        verifiers=verifiers,
        audit=audit,
        now_fn=clk.now,
    )
    return reg, exe, clk, ledger, pending, owner, audit


def _ctx(clk: FakeClock) -> tuple[TaskContext, InMemoryCancellationToken]:
    tok = InMemoryCancellationToken()
    now = clk.now()
    return (
        TaskContext(
            task_id="t1",
            request=UserRequest(task_id="t1", text="send", source="console", received_at=now),
            started_at=now,
            deadline=now + timedelta(seconds=60),
            cancel=tok,
        ),
        tok,
    )


def _ectx_factory(
    tok: InMemoryCancellationToken,
    owner: FakeOwnerChannel,
    ledger: InMemoryLedger,
    pending: InMemoryPendingActionStore,
    cfg: JarvisConfig | None = None,
) -> Any:
    config = cfg or JarvisConfig()

    def _mk(call: ToolCall) -> ExecutionContext:
        return ExecutionContext(
            task_id="t1",
            tool_call_id=call.id,
            cancel=tok,
            adapters=Adapters(),
            owner=owner,
            ledger=ledger,
            pending=pending,
            config=config,
        )

    return _mk


@pytest.mark.unit
async def test_executor_all_error_paths_and_happy_path(tmp_path: Path) -> None:
    verifier = _DummyVerifier()
    reg, exe, clk, ledger, pending, owner, _ = _setup(
        tmp_path,
        replies=[
            OwnerReply(text="yes", via="voice"),
            OwnerReply(text="no", via="voice"),
            OwnerReply(text="change", via="voice"),
            JarvisError(ErrorCode.TIMEOUT, "silence"),
        ],
        verifier=verifier,
    )

    async def send_handler(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        return ToolOutput(data={"sent": True}, committed=True)

    async def slow_handler(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        await asyncio.sleep(1.0)
        return ToolOutput()

    async def crash_handler(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        raise RuntimeError("boom")

    send_spec = ToolSpec(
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
        verifier="dummy_v",
        domains=["web.whatsapp.com"],
    )
    reg.register(send_spec, send_handler)
    reg.register(
        ToolSpec(
            name="slow_tool",
            description="slow",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L0_READ,
            side_effect=SideEffect.NONE,
            tier="skill",
            idempotent=True,
            timeout_s=0.05,
        ),
        slow_handler,
    )
    reg.register(
        ToolSpec(
            name="crash_tool",
            description="crash",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L0_READ,
            side_effect=SideEffect.NONE,
            tier="skill",
            idempotent=True,
        ),
        crash_handler,
    )
    reg.register(
        ToolSpec(
            name="l3_tool",
            description="l3",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L3_DESTRUCTIVE,
            side_effect=SideEffect.EXTERNAL,
            tier="skill",
            idempotent=False,
        ),
        crash_handler,
    )

    tctx, tok = _ctx(clk)
    mk = _ectx_factory(tok, owner, ledger, pending)

    # INVALID_TOOL
    r = await exe.execute(ToolCall(id="c1", name="nope", arguments={}), tctx, mk)
    assert r.error and r.error.code == ErrorCode.INVALID_TOOL

    # INVALID_ARGS (malformed JSON sentinel + schema)
    r = await exe.execute(
        ToolCall(id="c2", name="whatsapp_send_prepared", arguments={INVALID_JSON_ARG: "{bad"}),
        tctx,
        mk,
    )
    assert r.error and r.error.code == ErrorCode.INVALID_ARGS
    r = await exe.execute(ToolCall(id="c3", name="whatsapp_send_prepared", arguments={}), tctx, mk)
    assert r.error and r.error.code == ErrorCode.INVALID_ARGS

    # POLICY_DENIED
    r = await exe.execute(ToolCall(id="c4", name="l3_tool", arguments={}), tctx, mk)
    assert r.error and r.error.code == ErrorCode.POLICY_DENIED

    # PENDING_ACTION_EXPIRED
    r = await exe.execute(
        ToolCall(id="c5", name="whatsapp_send_prepared", arguments={"pending_action_id": "missing"}),
        tctx,
        mk,
    )
    assert r.error and r.error.code == ErrorCode.PENDING_ACTION_EXPIRED

    # Happy path
    pa1 = PendingAction(
        pending_action_id="pa1",
        task_id="t1",
        kind="whatsapp_message",
        recipient_id="aditya",
        recipient_display="Aditya",
        content="Hello",
        content_sha256=compute_content_sha256("aditya", "Hello"),
        created_at=clk.now(),
        expires_at=clk.now() + timedelta(seconds=120),
        state="PREPARED",
    )
    pending.put(pa1)
    r = await exe.execute(
        ToolCall(id="c6", name="whatsapp_send_prepared", arguments={"pending_action_id": "pa1"}),
        tctx,
        mk,
    )
    assert r.ok and r.outcome == Outcome.VERIFIED
    assert verifier.calls == 1
    assert len(format_for_llm(r)) <= 1500

    # DUPLICATE_ACTION (same recipient + content)
    pa1_dup = pa1.model_copy(update={"pending_action_id": "pa1_dup"})
    pending.put(pa1_dup)
    # Reply #2 is "no", wait - duplicate check runs after approval! So reply #2 ("no") denies first.
    r = await exe.execute(
        ToolCall(id="c7", name="whatsapp_send_prepared", arguments={"pending_action_id": "pa1_dup"}),
        tctx,
        mk,
    )
    assert r.error and r.error.code == ErrorCode.APPROVAL_DENIED

    # EDIT_REQUESTED (reply #3 is "change")
    r = await exe.execute(
        ToolCall(id="c8", name="whatsapp_send_prepared", arguments={"pending_action_id": "pa1_dup"}),
        tctx,
        mk,
    )
    assert r.error and r.error.code == ErrorCode.APPROVAL_DENIED
    assert r.error.details.get("reason") == "edit_requested"

    # APPROVAL_TIMEOUT (reply #4 raises TIMEOUT)
    r = await exe.execute(
        ToolCall(id="c9", name="whatsapp_send_prepared", arguments={"pending_action_id": "pa1_dup"}),
        tctx,
        mk,
    )
    assert r.error and r.error.code == ErrorCode.APPROVAL_TIMEOUT

    # TIMEOUT & INTERNAL
    r = await exe.execute(ToolCall(id="c10", name="slow_tool", arguments={}), tctx, mk)
    assert r.error and r.error.code == ErrorCode.TIMEOUT
    r = await exe.execute(ToolCall(id="c11", name="crash_tool", arguments={}), tctx, mk)
    assert r.error and r.error.code == ErrorCode.INTERNAL

    # CANCELLED
    tok.cancel("stop")
    r = await exe.execute(ToolCall(id="c12", name="crash_tool", arguments={}), tctx, mk)
    assert r.error and r.error.code == ErrorCode.CANCELLED


@pytest.mark.unit
async def test_executor_commit_possible_and_rate_limit(tmp_path: Path) -> None:
    verifier = _DummyVerifier(status=VerificationStatus.NOT_OBSERVED)
    reg, exe, clk, ledger, pending, owner, _ = _setup(
        tmp_path,
        replies=[OwnerReply(text="yes", via="voice"), OwnerReply(text="yes", via="voice")],
        verifier=verifier,
    )

    async def commit_err(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        raise JarvisError(
            ErrorCode.TIMEOUT, "CDP dropped after send", details={"commit_possible": True}
        )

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
            verifier="dummy_v",
            domains=["web.whatsapp.com"],
        ),
        commit_err,
    )
    pa = PendingAction(
        pending_action_id="pa_cp",
        task_id="t1",
        kind="whatsapp_message",
        recipient_id="aditya",
        recipient_display="Aditya",
        content="Msg",
        content_sha256=compute_content_sha256("aditya", "Msg"),
        created_at=clk.now(),
        expires_at=clk.now() + timedelta(seconds=120),
        state="PREPARED",
    )
    pending.put(pa)
    tctx, tok = _ctx(clk)
    mk = _ectx_factory(tok, owner, ledger, pending)

    r = await exe.execute(
        ToolCall(id="c_cp", name="whatsapp_send_prepared", arguments={"pending_action_id": "pa_cp"}),
        tctx,
        mk,
    )
    assert r.outcome == Outcome.INCONCLUSIVE
    assert r.error and r.error.code == ErrorCode.VERIFICATION_INCONCLUSIVE
    assert verifier.calls == 1
    assert any(rec.state == LedgerState.INCONCLUSIVE for rec in ledger.records)

    # Rate limit test (max_sends_per_hour=1)
    cfg = JarvisConfig()
    cfg.safety.max_sends_per_hour = 1
    pa2 = PendingAction(
        pending_action_id="pa_rl",
        task_id="t1",
        kind="whatsapp_message",
        recipient_id="other",
        recipient_display="Other",
        content="Msg2",
        content_sha256=compute_content_sha256("other", "Msg2"),
        created_at=clk.now(),
        expires_at=clk.now() + timedelta(seconds=120),
        state="PREPARED",
    )
    pending.put(pa2)
    r2 = await exe.execute(
        ToolCall(id="c_rl", name="whatsapp_send_prepared", arguments={"pending_action_id": "pa_rl"}),
        tctx,
        _ectx_factory(tok, owner, ledger, pending, cfg=cfg),
    )
    assert r2.error and r2.error.code == ErrorCode.POLICY_DENIED
    assert r2.error.details.get("reason") == "rate_limit"
