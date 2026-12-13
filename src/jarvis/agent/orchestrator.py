from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from jarvis.agent.spoken_templates import SpokenTemplates
from jarvis.config import JarvisConfig
from jarvis.contracts import (
    ActionExecutor,
    ErrorCode,
    ExecutionContext,
    JarvisError,
    LLMProvider,
    LLMRequest,
    Message,
    Orchestrator,
    Outcome,
    OwnerChannel,
    Role,
    SideEffect,
    TaskContext,
    TaskResult,
    ToolCall,
    ToolRegistry,
    ToolResult,
    UserRequest,
)
from jarvis.llm import build_messages

_TERMINAL_CODES = frozenset(
    {
        ErrorCode.CANCELLED,
        ErrorCode.POLICY_DENIED,
        ErrorCode.APPROVAL_DENIED,
        ErrorCode.APPROVAL_TIMEOUT,
        ErrorCode.DUPLICATE_ACTION,
        ErrorCode.VERIFICATION_INCONCLUSIVE,
    }
)

_ORDINALS: dict[str, int] = {
    "1": 0,
    "first": 0,
    "one": 0,
    "the first one": 0,
    "2": 1,
    "second": 1,
    "two": 1,
    "the second one": 1,
    "3": 2,
    "third": 2,
    "three": 2,
    "the third one": 2,
    "4": 3,
    "fourth": 3,
    "four": 3,
    "the fourth one": 3,
}


def _resolve_candidate_deterministically(
    reply_text: str, candidates: list[dict[str, Any]]
) -> dict[str, Any] | None:
    norm = re.sub(r"[^\w\s]", "", reply_text.lower()).strip()
    if norm in _ORDINALS:
        idx = _ORDINALS[norm]
        if 0 <= idx < len(candidates):
            return candidates[idx]
    for cand in candidates:
        disp = str(cand.get("display", "")).lower().strip()
        if disp and norm == re.sub(r"[^\w\s]", "", disp).strip():
            return cand
    return None


class RuntimeOrchestrator(Orchestrator):
    """Bounded tool-calling loop with deterministic safety and template replies."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        provider: LLMProvider,
        registry: ToolRegistry,
        executor: ActionExecutor,
        ectx_factory: Callable[[ToolCall], ExecutionContext],
        fallback_providers: list[LLMProvider] | None = None,
    ) -> None:
        self._config = config
        self._provider = provider
        self._registry = registry
        self._executor = executor
        self._ectx_factory = ectx_factory
        self._fallback_providers = list(fallback_providers or [])
        self.last_task_summary: str | None = None

    def _approx_tokens(self, messages: list[Message]) -> int:
        return sum(len(m.content or "") for m in messages) // 4

    async def _call_llm_with_retry(self, req: LLMRequest, ctx: TaskContext) -> Any:
        providers = [self._provider, *self._fallback_providers]
        for p_idx, prov in enumerate(providers):
            backoffs = (0.5, 1.5) if p_idx == 0 else ()
            attempt = 0
            while True:
                try:
                    return await prov.chat(req, token=ctx.cancel)
                except JarvisError as exc:
                    if exc.code != ErrorCode.PROVIDER_ERROR or not exc.retryable:
                        raise
                    if attempt < len(backoffs):
                        await asyncio.sleep(backoffs[attempt])
                        attempt += 1
                        continue
                    break
        raise JarvisError(ErrorCode.PROVIDER_ERROR, "All LLM providers failed", retryable=False)

    async def handle(self, req: UserRequest, ctx: TaskContext, owner: OwnerChannel) -> TaskResult:
        messages = build_messages(req, last_task_summary=ctx.last_task_summary or self.last_task_summary)
        tools = self._registry.llm_tools()
        tool_results: list[ToolResult] = []
        repairs = 0

        for step in range(self._config.llm.max_steps):
            ctx.step = step + 1
            if ctx.cancel.cancelled:
                summary = SpokenTemplates.for_error(ErrorCode.CANCELLED)
                return TaskResult(
                    task_id=req.task_id,
                    outcome=Outcome.CANCELLED,
                    spoken_summary=summary,
                    tool_results=tool_results,
                )
            if datetime.now(UTC) >= ctx.deadline:
                summary = SpokenTemplates.for_error(ErrorCode.TIMEOUT)
                return TaskResult(
                    task_id=req.task_id,
                    outcome=Outcome.FAILED,
                    spoken_summary=summary,
                    tool_results=tool_results,
                )
            if self._approx_tokens(messages) > self._config.llm.max_prompt_tokens:
                summary = SpokenTemplates.for_error(ErrorCode.TIMEOUT)
                return TaskResult(
                    task_id=req.task_id,
                    outcome=Outcome.FAILED,
                    spoken_summary=summary,
                    tool_results=tool_results,
                )

            llm_req = LLMRequest(
                messages=messages,
                tools=tools,
                tool_choice="auto",
                temperature=self._config.llm.temperature,
                parallel_tool_calls=self._config.llm.parallel_tool_calls,
                timeout_s=self._config.llm.request_timeout_seconds,
            )
            try:
                resp = await self._call_llm_with_retry(llm_req, ctx)
            except JarvisError as exc:
                outcome = Outcome.CANCELLED if exc.code == ErrorCode.CANCELLED else Outcome.FAILED
                summary = SpokenTemplates.for_error(exc.code)
                return TaskResult(
                    task_id=req.task_id, outcome=outcome, spoken_summary=summary, tool_results=tool_results
                )

            assistant_msg = resp.message
            messages.append(assistant_msg)

            if not assistant_msg.tool_calls:
                # Never let free LLM text claim success for a non-verified consequential tool (F7)
                if tool_results:
                    last = tool_results[-1]
                    if last.outcome != Outcome.VERIFIED:
                        summary = SpokenTemplates.for_tool_result(last)
                        return TaskResult(
                            task_id=req.task_id,
                            outcome=last.outcome,
                            spoken_summary=summary,
                            tool_results=tool_results,
                        )
                    if last.verification is not None:
                        summary = SpokenTemplates.for_verification(last.verification)
                        self.last_task_summary = summary
                        return TaskResult(
                            task_id=req.task_id,
                            outcome=Outcome.VERIFIED,
                            spoken_summary=summary,
                            tool_results=tool_results,
                        )
                text = (assistant_msg.content or "").strip() or "Done."
                self.last_task_summary = text[:200]
                return TaskResult(
                    task_id=req.task_id,
                    outcome=Outcome.VERIFIED,
                    spoken_summary=text,
                    tool_results=tool_results,
                )

            # Reject parallel side-effecting tool calls
            if len(assistant_msg.tool_calls) > 1:
                has_side_effect = False
                for tc in assistant_msg.tool_calls:
                    try:
                        spec, _ = self._registry.get(tc.name)
                        if spec.side_effect != SideEffect.NONE:
                            has_side_effect = True
                    except JarvisError:
                        has_side_effect = True
                if has_side_effect:
                    for tc in assistant_msg.tool_calls:
                        messages.append(
                            Message(
                                role=Role.TOOL,
                                tool_call_id=tc.id,
                                name=tc.name,
                                content='{"error":"INVALID_ARGS","message":"Call one tool at a time."}',
                            )
                        )
                    repairs += 1
                    if repairs > 2:
                        return TaskResult(
                            task_id=req.task_id,
                            outcome=Outcome.FAILED,
                            spoken_summary=SpokenTemplates.for_error(ErrorCode.INVALID_ARGS),
                            tool_results=tool_results,
                        )
                    continue

            # Sequential execution
            for tc in assistant_msg.tool_calls:
                res = await self._executor.execute(tc, ctx, self._ectx_factory)
                tool_results.append(res)
                messages.append(
                    Message(
                        role=Role.TOOL,
                        tool_call_id=tc.id,
                        name=tc.name,
                        content=res.to_llm_content(),
                    )
                )

                if res.error is not None:
                    code = res.error.code
                    # CR-03: Edit flow
                    if (
                        code == ErrorCode.APPROVAL_DENIED
                        and res.error.details.get("reason") == "edit_requested"
                    ):
                        await owner.say("What should the message say instead?", token=ctx.cancel)
                        reply = await owner.listen_short(
                            max_seconds=self._config.safety.approval_timeout_seconds,
                            token=ctx.cancel,
                        )
                        messages.append(
                            Message(
                                role=Role.USER,
                                content=(
                                    f"Owner requested edit. New message wording: {reply.text}. "
                                    "Cancel the old prepared message and prepare the updated message."
                                ),
                            )
                        )
                        continue

                    if code in _TERMINAL_CODES:
                        summary = SpokenTemplates.for_tool_result(res)
                        return TaskResult(
                            task_id=req.task_id,
                            outcome=res.outcome,
                            spoken_summary=summary,
                            tool_results=tool_results,
                        )

                    if code in {ErrorCode.INVALID_ARGS, ErrorCode.INVALID_TOOL}:
                        repairs += 1
                        if repairs > 2:
                            return TaskResult(
                                task_id=req.task_id,
                                outcome=Outcome.FAILED,
                                spoken_summary=SpokenTemplates.for_error(code),
                                tool_results=tool_results,
                            )

                    if code == ErrorCode.NOT_LOGGED_IN:
                        return TaskResult(
                            task_id=req.task_id,
                            outcome=Outcome.FAILED,
                            spoken_summary=SpokenTemplates.for_error(code),
                            tool_results=tool_results,
                        )

                # Ambiguity loop
                if res.ok and res.output and res.output.data.get("status") == "AMBIGUOUS":
                    question = str(res.output.data.get("question_for_owner", "Which contact did you mean?"))
                    candidates = list(res.output.data.get("candidates") or [])
                    await owner.say(question, token=ctx.cancel)
                    reply = await owner.listen_short(
                        max_seconds=self._config.safety.approval_timeout_seconds,
                        token=ctx.cancel,
                    )
                    chosen = _resolve_candidate_deterministically(reply.text, candidates)
                    if chosen is not None:
                        messages.append(
                            Message(
                                role=Role.USER,
                                content=(
                                    f"Owner chose candidate id={chosen['id']} ({chosen.get('display', '')})."
                                ),
                            )
                        )
                    else:
                        valid_ids = [c.get("id") for c in candidates]
                        messages.append(
                            Message(
                                role=Role.USER,
                                content=(
                                    f"Owner replied: '{reply.text}'. "
                                    f"Map this to one of contact_choice in {valid_ids} and call again."
                                ),
                            )
                        )

        return TaskResult(
            task_id=req.task_id,
            outcome=Outcome.FAILED,
            spoken_summary=SpokenTemplates.for_error(ErrorCode.TIMEOUT),
            tool_results=tool_results,
        )
