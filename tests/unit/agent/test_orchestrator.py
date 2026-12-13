from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from tests.fakes import FakeOwnerChannel, InMemoryCancellationToken, InMemoryLedger, ScriptedLLMProvider

from jarvis.agent import RuntimeOrchestrator, SpokenTemplates
from jarvis.config import JarvisConfig
from jarvis.contracts import (
    INVALID_JSON_ARG,
    Adapters,
    ErrorCode,
    ExecutionContext,
    JarvisError,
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


def _make_orch(
    responses: list[LLMResponse | Exception],
    *,
    replies: list[OwnerReply | Exception] | None = None,
    fallback_providers: list[ScriptedLLMProvider] | None = None,
    max_steps: int = 12,
) -> tuple[
    RuntimeOrchestrator, RuntimeToolRegistry, RuntimePendingActionStore, FakeOwnerChannel, JarvisConfig
]:
    cfg = JarvisConfig()
    cfg.llm.max_steps = max_steps
    reg = RuntimeToolRegistry()
    policy = RuntimePolicyEngine.from_file(Path("config/policy.example.toml"))
    pending = RuntimePendingActionStore()
    ledger = InMemoryLedger()
    owner = FakeOwnerChannel(replies=replies)
    exe = RuntimeActionExecutor(registry=reg, policy=policy, approvals=RuntimeApprovalManager())
    tok = InMemoryCancellationToken()

    def ectx_factory(call: ToolCall) -> ExecutionContext:
        return ExecutionContext(
            task_id="t1",
            tool_call_id=call.id,
            cancel=tok,
            adapters=Adapters(),
            owner=owner,
            ledger=ledger,
            pending=pending,
            config=cfg,
        )

    orch = RuntimeOrchestrator(
        config=cfg,
        provider=ScriptedLLMProvider(responses),
        registry=reg,
        executor=exe,
        ectx_factory=ectx_factory,
        fallback_providers=list(fallback_providers or []),
    )
    return orch, reg, pending, owner, cfg


def _tctx(cfg: JarvisConfig) -> TaskContext:
    now = datetime.now(UTC)
    tok = InMemoryCancellationToken()
    return TaskContext(
        task_id="t1",
        request=UserRequest(task_id="t1", text="Message Aditya", source="console", received_at=now),
        started_at=now,
        deadline=now + timedelta(seconds=60),
        cancel=tok,
    )


def _llm_resp(content: str | None = None, tool_calls: list[ToolCall] | None = None) -> LLMResponse:
    return LLMResponse(
        message=Message(role=Role.ASSISTANT, content=content, tool_calls=tool_calls or []),
        finish_reason="tool_calls" if tool_calls else "stop",
        model="m",
        provider="scripted",
        latency_s=0.01,
    )


@pytest.mark.unit
async def test_orchestrator_repair_limit_and_parallel_rejection() -> None:
    # 1. Parallel side-effecting tool calls rejected, then >2 repairs fails
    orch, reg, _, owner, cfg = _make_orch(
        [
            _llm_resp(
                tool_calls=[
                    ToolCall(id="1", name="t_l1", arguments={}),
                    ToolCall(id="2", name="t_l1", arguments={}),
                ]
            ),
            _llm_resp(tool_calls=[ToolCall(id="3", name="t_l1", arguments={INVALID_JSON_ARG: "bad"})]),
            _llm_resp(tool_calls=[ToolCall(id="4", name="t_l1", arguments={INVALID_JSON_ARG: "bad"})]),
        ]
    )

    async def h(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        return ToolOutput(data={"ok": True})

    reg.register(
        ToolSpec(
            name="t_l1",
            description="l1",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L1_INTERACT,
            side_effect=SideEffect.LOCAL_UI,
            tier="skill",
            idempotent=True,
        ),
        h,
    )
    res = await orch.handle(_tctx(cfg).request, _tctx(cfg), owner)
    assert res.outcome == Outcome.FAILED
    assert res.spoken_summary == SpokenTemplates.for_error(ErrorCode.INVALID_ARGS)


@pytest.mark.unit
async def test_orchestrator_ambiguity_and_edit_flow() -> None:
    orch, reg, pending, owner, cfg = _make_orch(
        [
            _llm_resp(tool_calls=[ToolCall(id="1", name="wa_prep", arguments={"q": "Aditya"})]),
            _llm_resp(
                tool_calls=[ToolCall(id="2", name="wa_prep", arguments={"q": "Aditya", "choice": "c2"})]
            ),
            _llm_resp(
                tool_calls=[
                    ToolCall(id="3", name="whatsapp_send_prepared", arguments={"pending_action_id": "pa1"})
                ]
            ),
            _llm_resp(
                tool_calls=[ToolCall(id="4", name="wa_prep", arguments={"q": "Aditya", "choice": "c2"})]
            ),
            _llm_resp(
                tool_calls=[
                    ToolCall(id="5", name="whatsapp_send_prepared", arguments={"pending_action_id": "pa2"})
                ]
            ),
            _llm_resp(content="I sent it!"),
        ],
        replies=[
            OwnerReply(text="the second one", via="voice"),  # ambiguity
            OwnerReply(text="change", via="voice"),  # approval -> edit requested
            OwnerReply(text="Tell him 3 PM.", via="voice"),  # new wording
            OwnerReply(text="yes", via="voice"),  # approval -> approved
        ],
    )

    prep_count = 0

    async def prep_h(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        nonlocal prep_count
        prep_count += 1
        if "choice" not in args:
            return ToolOutput(
                data={
                    "status": "AMBIGUOUS",
                    "candidates": [{"id": "c1", "display": "Aditya A"}, {"id": "c2", "display": "Aditya B"}],
                    "question_for_owner": "Aditya A or Aditya B?",
                }
            )
        pid = "pa1" if prep_count == 2 else "pa2"
        txt = "2 PM" if pid == "pa1" else "3 PM"
        now = datetime.now(UTC)
        pending.put(
            PendingAction(
                pending_action_id=pid,
                task_id="t1",
                kind="whatsapp_message",
                recipient_id="aditya_b",
                recipient_display="Aditya B",
                content=txt,
                content_sha256=compute_content_sha256("aditya_b", txt),
                created_at=now,
                expires_at=now + timedelta(seconds=120),
                state="PREPARED",
            )
        )
        return ToolOutput(data={"status": "PREPARED", "pending_action_id": pid}, pending_action_id=pid)

    async def send_h(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        return ToolOutput(data={"sent": True}, committed=True)

    reg.register(
        ToolSpec(
            name="wa_prep",
            description="prep",
            parameters={
                "type": "object",
                "properties": {"q": {"type": "string"}, "choice": {"type": "string"}},
                "required": ["q"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L1_INTERACT,
            side_effect=SideEffect.LOCAL_UI,
            tier="skill",
            idempotent=True,
        ),
        prep_h,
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
            domains=["web.whatsapp.com"],
        ),
        send_h,
    )

    res = await orch.handle(_tctx(cfg).request, _tctx(cfg), owner)
    assert res.outcome == Outcome.VERIFIED
    assert orch.last_task_summary is not None


@pytest.mark.unit
async def test_orchestrator_fallback_provider_and_f7_guard() -> None:
    fb = ScriptedLLMProvider([_llm_resp(content="Fallback ok")])
    orch, _, _, owner, cfg = _make_orch(
        [
            JarvisError(ErrorCode.PROVIDER_ERROR, "429", retryable=True),
            JarvisError(ErrorCode.PROVIDER_ERROR, "429", retryable=True),
            JarvisError(ErrorCode.PROVIDER_ERROR, "503", retryable=True),
        ],
        fallback_providers=[fb],
    )
    res = await orch.handle(_tctx(cfg).request, _tctx(cfg), owner)
    assert res.outcome == Outcome.VERIFIED
    assert res.spoken_summary == "Fallback ok"


@pytest.mark.unit
async def test_orchestrator_budgets_cancel_terminal_and_f7_guard() -> None:
    # 1. Cancelled before loop
    orch, _, _, owner, cfg = _make_orch([])
    ctx = _tctx(cfg)
    ctx.cancel.cancel("stop")
    res = await orch.handle(ctx.request, ctx, owner)
    assert res.outcome == Outcome.CANCELLED

    # 2. Deadline expired
    ctx_exp = _tctx(cfg)
    ctx_exp.deadline = datetime.now(UTC) - timedelta(seconds=1)
    res2 = await orch.handle(ctx_exp.request, ctx_exp, owner)
    assert res2.outcome == Outcome.FAILED

    # 3. NOT_LOGGED_IN terminal + F7 guard
    orch3, reg3, _, owner3, cfg3 = _make_orch(
        [
            _llm_resp(tool_calls=[ToolCall(id="1", name="wa_qr", arguments={})]),
        ]
    )

    async def qr_h(args: dict[str, Any], ectx: ExecutionContext) -> ToolOutput:
        raise JarvisError(ErrorCode.NOT_LOGGED_IN, "QR")

    reg3.register(
        ToolSpec(
            name="wa_qr",
            description="qr",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L0_READ,
            side_effect=SideEffect.NONE,
            tier="skill",
            idempotent=True,
        ),
        qr_h,
    )
    res3 = await orch3.handle(_tctx(cfg3).request, _tctx(cfg3), owner3)
    assert res3.outcome == Outcome.FAILED
    assert "QR code" in res3.spoken_summary

    # 4. max_steps exhausted
    orch4, reg4, _, owner4, cfg4 = _make_orch(
        [_llm_resp(tool_calls=[ToolCall(id="1", name="noop", arguments={})])],
        max_steps=1,
    )

    async def noop_h(args: dict[str, Any], ectx: ExecutionContext) -> ToolOutput:
        return ToolOutput(data={"ok": True})

    reg4.register(
        ToolSpec(
            name="noop",
            description="noop",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L0_READ,
            side_effect=SideEffect.NONE,
            tier="skill",
            idempotent=True,
        ),
        noop_h,
    )
    res4 = await orch4.handle(_tctx(cfg4).request, _tctx(cfg4), owner4)
    assert res4.outcome == Outcome.FAILED

    # 5. max_prompt_tokens exceeded & non-retryable PROVIDER_ERROR & F7 non-verified text guard
    orch5, _, _, owner5, cfg5 = _make_orch([])
    cfg5.llm.max_prompt_tokens = 1
    res5 = await orch5.handle(_tctx(cfg5).request, _tctx(cfg5), owner5)
    assert res5.outcome == Outcome.FAILED

    orch6, _, _, owner6, cfg6 = _make_orch(
        [
            JarvisError(ErrorCode.PROVIDER_ERROR, "400", retryable=False),
        ]
    )
    res6 = await orch6.handle(_tctx(cfg6).request, _tctx(cfg6), owner6)
    assert res6.outcome == Outcome.FAILED

    orch7, reg7, _, owner7, cfg7 = _make_orch(
        [
            _llm_resp(tool_calls=[ToolCall(id="1", name="t_fail", arguments={})]),
            _llm_resp(content="I sent it!"),
        ]
    )

    async def fail_h(args: dict[str, Any], ectx: ExecutionContext) -> ToolOutput:
        raise JarvisError(ErrorCode.ELEMENT_NOT_FOUND, "missing")

    reg7.register(
        ToolSpec(
            name="t_fail",
            description="fail",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L0_READ,
            side_effect=SideEffect.NONE,
            tier="skill",
            idempotent=True,
        ),
        fail_h,
    )
    res7 = await orch7.handle(_tctx(cfg7).request, _tctx(cfg7), owner7)
    assert res7.outcome == Outcome.FAILED
    assert res7.spoken_summary == SpokenTemplates.for_error(ErrorCode.ELEMENT_NOT_FOUND)
