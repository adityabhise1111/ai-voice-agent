from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import jsonschema

from jarvis.contracts import (
    INVALID_JSON_ARG,
    ActionExecutor,
    ApprovalManager,
    ErrorCode,
    ExecutionContext,
    JarvisError,
    LedgerState,
    Outcome,
    PendingAction,
    PolicyDecision,
    PolicyEngine,
    SideEffect,
    TaskContext,
    ToolCall,
    ToolError,
    ToolOutput,
    ToolRegistry,
    ToolResult,
    VerificationResult,
    Verifier,
    compute_content_sha256,
)
from jarvis.observability import AuditWriter
from jarvis.safety import build_approval_request, compute_idempotency_key

_BLOCKING_LEDGER_STATES = frozenset({
    LedgerState.EXECUTING,
    LedgerState.COMMITTED_UNVERIFIED,
    LedgerState.VERIFIED,
    LedgerState.INCONCLUSIVE,
})


class RuntimeActionExecutor(ActionExecutor):
    """The single deterministic path to side effects (INTERFACES §6.2)."""

    def __init__(
        self,
        *,
        registry: ToolRegistry,
        policy: PolicyEngine,
        approvals: ApprovalManager,
        verifiers: dict[str, Verifier] | None = None,
        audit: AuditWriter | None = None,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self._registry = registry
        self._policy = policy
        self._approvals = approvals
        self._verifiers = verifiers or {}
        self._audit = audit
        self._now = now_fn or (lambda: datetime.now(UTC))

    def _audit_event(
        self, kind: Any, data: dict[str, Any], *, task_id: str
    ) -> None:
        if self._audit is not None:
            self._audit.write(kind, data, task_id=task_id)

    def _fail(
        self,
        call: ToolCall,
        started_at: datetime,
        t0: float,
        *,
        code: ErrorCode,
        message: str,
        outcome: Outcome = Outcome.FAILED,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
        verification: VerificationResult | None = None,
    ) -> ToolResult:
        self._audit_event(
            "error",
            {"tool": call.name, "code": code.value, "message": message},
            task_id=call.id,
        )
        return ToolResult(
            tool_call_id=call.id,
            tool_name=call.name,
            ok=False,
            outcome=outcome,
            output=None,
            error=ToolError(
                code=code,
                message=message,
                retryable=retryable,
                details=details or {},
            ),
            verification=verification,
            started_at=started_at,
            duration_s=round(time.perf_counter() - t0, 4),
        )

    async def execute(
        self,
        call: ToolCall,
        ctx: TaskContext,
        ectx_factory: Callable[[ToolCall], ExecutionContext],
    ) -> ToolResult:
        started_at = self._now()
        t0 = time.perf_counter()

        # 1. Registry lookup
        try:
            spec, handler = self._registry.get(call.name)
        except JarvisError as exc:
            return self._fail(
                call, started_at, t0, code=exc.code, message=exc.message, retryable=False
            )

        self._audit_event("tool_call", {"tool": spec.name, "args": call.arguments}, task_id=ctx.task_id)

        # 2. JSON-Schema validation (and INVALID_JSON_ARG sentinel per CR-16)
        if INVALID_JSON_ARG in call.arguments:
            return self._fail(
                call,
                started_at,
                t0,
                code=ErrorCode.INVALID_ARGS,
                message="Malformed JSON arguments from model",
            )
        try:
            jsonschema.validate(instance=call.arguments, schema=spec.parameters)
        except jsonschema.ValidationError as exc:
            return self._fail(
                call,
                started_at,
                t0,
                code=ErrorCode.INVALID_ARGS,
                message=f"Invalid tool arguments: {exc.message}",
            )

        # 3. Cancellation check
        if ctx.cancel.cancelled:
            return self._fail(
                call,
                started_at,
                t0,
                code=ErrorCode.CANCELLED,
                message="Task cancelled",
                outcome=Outcome.CANCELLED,
            )

        # 4. PolicyEngine.evaluate
        pol = self._policy.evaluate(spec, call.arguments, ctx)
        self._audit_event(
            "policy",
            {"tool": spec.name, "decision": pol.decision.value, "rule_id": pol.rule_id},
            task_id=ctx.task_id,
        )
        if pol.decision == PolicyDecision.DENY:
            return self._fail(
                call,
                started_at,
                t0,
                code=ErrorCode.POLICY_DENIED,
                message=pol.reason,
                outcome=Outcome.DENIED,
            )

        ectx = ectx_factory(call)

        # 5. PendingAction check if required
        pending: PendingAction | None = None
        if spec.requires_pending_action:
            pa_id = str(call.arguments.get("pending_action_id", ""))
            try:
                pending = ectx.pending.get(pa_id)
            except JarvisError as exc:
                return self._fail(call, started_at, t0, code=exc.code, message=exc.message)
            if pending is None or pending.state in {"EXPIRED", "CANCELLED", "COMMITTED"}:
                return self._fail(
                    call,
                    started_at,
                    t0,
                    code=ErrorCode.PENDING_ACTION_EXPIRED,
                    message="Pending action is missing or no longer active",
                )
            if self._now() >= pending.expires_at:
                ectx.pending.expire_due(self._now())
                return self._fail(
                    call,
                    started_at,
                    t0,
                    code=ErrorCode.PENDING_ACTION_EXPIRED,
                    message="Pending action expired before approval",
                )
            expected_hash = compute_content_sha256(pending.recipient_id, pending.content)
            if pending.content_sha256 != expected_hash:
                return self._fail(
                    call,
                    started_at,
                    t0,
                    code=ErrorCode.CONTENT_MISMATCH,
                    message="Pending action hash mismatch",
                )

        # 6. ApprovalManager if REQUIRE_APPROVAL
        if pol.decision == PolicyDecision.REQUIRE_APPROVAL:
            if pending is not None:
                req = build_approval_request(pending, spec, ectx.config, now=self._now())
            else:
                from jarvis.contracts import ApprovalRequest, new_id

                recipient = str(call.arguments.get("recipient", "owner"))
                content = str(call.arguments.get("message", call.arguments))
                req = ApprovalRequest(
                    approval_id=new_id(),
                    task_id=ctx.task_id,
                    tool_name=spec.name,
                    risk=spec.risk,
                    title=f"Run {spec.name}",
                    recipient_display=recipient,
                    exact_content=content,
                    content_sha256=compute_content_sha256(recipient, content),
                    spoken_prompt=f"Allow {spec.name}?",
                    expires_at=self._now(),
                )
            self._audit_event(
                "approval_request",
                {"approval_id": req.approval_id, "tool": spec.name, "sha256": req.content_sha256},
                task_id=ctx.task_id,
            )
            dec = await self._approvals.request(req, ectx.owner, ctx.cancel)
            self._audit_event(
                "approval_decision",
                {"approval_id": dec.approval_id, "status": dec.status, "via": dec.via},
                task_id=ctx.task_id,
            )
            if dec.status == "EDIT_REQUESTED":
                return self._fail(
                    call,
                    started_at,
                    t0,
                    code=ErrorCode.APPROVAL_DENIED,
                    message="Owner requested edits",
                    outcome=Outcome.DENIED,
                    details={"reason": "edit_requested"},
                )
            if dec.status in {"DENIED", "UNCLEAR"}:
                return self._fail(
                    call,
                    started_at,
                    t0,
                    code=ErrorCode.APPROVAL_DENIED,
                    message="Owner denied approval",
                    outcome=Outcome.DENIED,
                )
            if dec.status == "TIMEOUT":
                return self._fail(
                    call,
                    started_at,
                    t0,
                    code=ErrorCode.APPROVAL_TIMEOUT,
                    message="Approval timed out",
                    outcome=Outcome.DENIED,
                )
            if dec.status == "CANCELLED":
                return self._fail(
                    call,
                    started_at,
                    t0,
                    code=ErrorCode.CANCELLED,
                    message="Approval cancelled",
                    outcome=Outcome.CANCELLED,
                )
            if dec.content_sha256 != req.content_sha256:
                return self._fail(
                    call,
                    started_at,
                    t0,
                    code=ErrorCode.CONTENT_MISMATCH,
                    message="Approval content hash mismatch",
                )
            # CR-18: re-check TTL after approval
            if pending is not None:
                if self._now() >= pending.expires_at:
                    ectx.pending.expire_due(self._now())
                    return self._fail(
                        call,
                        started_at,
                        t0,
                        code=ErrorCode.PENDING_ACTION_EXPIRED,
                        message="Pending action expired during approval",
                    )
                if pending.state == "PREPARED":
                    pending = ectx.pending.transition(pending.pending_action_id, "APPROVED")

        # 7. Idempotency & 8. Rate limit
        ledger_key: str | None = None
        if not spec.idempotent or spec.requires_pending_action or spec.side_effect == SideEffect.EXTERNAL:
            recipient_id = pending.recipient_id if pending is not None else str(
                call.arguments.get("recipient", spec.name)
            )
            content_sha = (
                pending.content_sha256
                if pending is not None
                else compute_content_sha256(recipient_id, str(call.arguments))
            )
            ledger_key = compute_idempotency_key(spec.name, recipient_id, content_sha, self._now())

            # CR-17: cross-bucket duplicate check in recent()
            dup_win = ectx.config.safety.duplicate_window_seconds
            recent_records = ectx.ledger.recent(dup_win)
            for rec in recent_records:
                if (
                    rec.tool_name == spec.name
                    and rec.recipient_id == recipient_id
                    and rec.content_sha256 == content_sha
                    and rec.state in _BLOCKING_LEDGER_STATES
                ):
                    return self._fail(
                        call,
                        started_at,
                        t0,
                        code=ErrorCode.DUPLICATE_ACTION,
                        message="Duplicate action within window",
                        outcome=Outcome.DENIED,
                    )

            # 8. Rate limit for EXTERNAL tools
            if spec.side_effect == SideEffect.EXTERNAL:
                hourly = ectx.ledger.recent(3600)
                active_keys = {
                    r.idempotency_key: r for r in hourly if r.tool_name == spec.name
                }
                send_count = sum(
                    1 for r in active_keys.values() if r.state in _BLOCKING_LEDGER_STATES
                )
                if send_count >= ectx.config.safety.max_sends_per_hour:
                    return self._fail(
                        call,
                        started_at,
                        t0,
                        code=ErrorCode.POLICY_DENIED,
                        message="Hourly send rate limit reached",
                        outcome=Outcome.DENIED,
                        details={"reason": "rate_limit"},
                    )

            try:
                ectx.ledger.begin(
                    ledger_key,
                    task_id=ctx.task_id,
                    tool_name=spec.name,
                    recipient_id=recipient_id,
                    content_sha256=content_sha,
                )
                self._audit_event("ledger", {"key": ledger_key, "state": "EXECUTING"}, task_id=ctx.task_id)
            except JarvisError as exc:
                return self._fail(
                    call, started_at, t0, code=exc.code, message=exc.message, outcome=Outcome.DENIED
                )

        # 9. Run handler under timeout_s
        output: ToolOutput | None = None
        commit_possible = False
        try:
            output = await asyncio.wait_for(handler(call.arguments, ectx), timeout=spec.timeout_s)
        except TimeoutError:
            if ledger_key is not None:
                ectx.ledger.transition(ledger_key, LedgerState.FAILED, note="timeout")
            return self._fail(
                call,
                started_at,
                t0,
                code=ErrorCode.TIMEOUT,
                message="Tool timed out",
                retryable=spec.idempotent,
            )
        except JarvisError as exc:
            if exc.details.get("commit_possible") is True:
                commit_possible = True
                if ledger_key is not None:
                    ectx.ledger.transition(
                        ledger_key, LedgerState.COMMITTED_UNVERIFIED, note="commit_possible"
                    )
            else:
                if ledger_key is not None:
                    st = LedgerState.CANCELLED if exc.code == ErrorCode.CANCELLED else LedgerState.FAILED
                    ectx.ledger.transition(ledger_key, st, note=exc.code.value)
                out = Outcome.CANCELLED if exc.code == ErrorCode.CANCELLED else Outcome.FAILED
                return self._fail(
                    call,
                    started_at,
                    t0,
                    code=exc.code,
                    message=exc.message,
                    outcome=out,
                    retryable=exc.retryable,
                    details=exc.details,
                )
        except Exception as exc:
            if ledger_key is not None:
                ectx.ledger.transition(ledger_key, LedgerState.FAILED, note=type(exc).__name__)
            return self._fail(
                call, started_at, t0, code=ErrorCode.INTERNAL, message=f"Internal error: {exc}"
            )

        # 10. Ledger COMMITTED_UNVERIFIED if committed
        if output is not None and output.committed and ledger_key is not None:
            ectx.ledger.transition(ledger_key, LedgerState.COMMITTED_UNVERIFIED, note="committed")
            self._audit_event(
                "ledger", {"key": ledger_key, "state": "COMMITTED_UNVERIFIED"}, task_id=ctx.task_id
            )

        # 11. Verifier (if declared)
        verification: VerificationResult | None = None
        final_outcome = Outcome.VERIFIED
        if spec.verifier is not None:
            verifier = self._verifiers.get(spec.verifier)
            if verifier is None:
                if ledger_key is not None:
                    ectx.ledger.transition(ledger_key, LedgerState.INCONCLUSIVE, note="missing_verifier")
                return self._fail(
                    call,
                    started_at,
                    t0,
                    code=ErrorCode.VERIFICATION_INCONCLUSIVE,
                    message=f"Verifier {spec.verifier!r} not registered",
                    outcome=Outcome.INCONCLUSIVE,
                )
            pre_state = pending.skill_state if pending is not None else {}
            if pending is None:
                # Provide a minimal PendingAction if verifier is called without pending
                pa_fallback = PendingAction(
                    pending_action_id=call.id,
                    task_id=ctx.task_id,
                    kind="whatsapp_message",
                    recipient_id="unknown",
                    recipient_display="unknown",
                    content="",
                    content_sha256=compute_content_sha256("unknown", ""),
                    created_at=started_at,
                    expires_at=started_at,
                    state="COMMITTING",
                )
                verification = await verifier.verify(pa_fallback, pre_state, ectx)
            else:
                verification = await verifier.verify(pending, pre_state, ectx)

            self._audit_event(
                "verification",
                {
                    "status": verification.status.value,
                    "outcome": verification.outcome.value,
                    "claim": verification.spoken_claim_level,
                },
                task_id=ctx.task_id,
            )
            final_outcome = verification.outcome
            if ledger_key is not None:
                l_state = {
                    Outcome.VERIFIED: LedgerState.VERIFIED,
                    Outcome.FAILED: LedgerState.FAILED,
                    Outcome.INCONCLUSIVE: LedgerState.INCONCLUSIVE,
                    Outcome.CANCELLED: LedgerState.CANCELLED,
                    Outcome.DENIED: LedgerState.FAILED,
                }[final_outcome]
                ectx.ledger.transition(ledger_key, l_state, note=verification.status.value)
        elif ledger_key is not None:
            ectx.ledger.transition(ledger_key, LedgerState.VERIFIED, note="no_verifier")

        if commit_possible and final_outcome != Outcome.VERIFIED:
            return self._fail(
                call,
                started_at,
                t0,
                code=ErrorCode.VERIFICATION_INCONCLUSIVE,
                message="Error after send; verification did not confirm send",
                outcome=Outcome.INCONCLUSIVE,
                verification=verification,
            )

        if final_outcome == Outcome.FAILED:
            return self._fail(
                call,
                started_at,
                t0,
                code=ErrorCode.VERIFICATION_FAILED,
                message="Verification failed",
                outcome=Outcome.FAILED,
                verification=verification,
            )
        if final_outcome == Outcome.INCONCLUSIVE:
            return self._fail(
                call,
                started_at,
                t0,
                code=ErrorCode.VERIFICATION_INCONCLUSIVE,
                message="Verification inconclusive",
                outcome=Outcome.INCONCLUSIVE,
                verification=verification,
            )

        return ToolResult(
            tool_call_id=call.id,
            tool_name=spec.name,
            ok=True,
            outcome=final_outcome,
            output=output,
            error=None,
            verification=verification,
            started_at=started_at,
            duration_s=round(time.perf_counter() - t0, 4),
        )
