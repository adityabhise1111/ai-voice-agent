from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from jarvis.contracts.common import ErrorCode, Outcome, RiskLevel, SideEffect
from jarvis.contracts.llm import LLMToolSpec, ToolCall
from jarvis.contracts.verification import VerificationResult

if TYPE_CHECKING:
    from jarvis.config import JarvisConfig
    from jarvis.contracts.browser import BrowserAdapter
    from jarvis.contracts.safety import ActionLedger, CancellationToken, PendingActionStore
    from jarvis.contracts.tasks import TaskContext
    from jarvis.contracts.voice import OwnerChannel
else:
    JarvisConfig = Any


class Adapters(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    browser: BrowserAdapter | None = None
    desktop: Any | None = None


class ToolSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    description: str
    parameters: dict[str, Any]
    risk: RiskLevel
    side_effect: SideEffect
    tier: Literal["skill", "primitive"]
    exposed_to_llm: bool = True
    idempotent: bool
    requires_pending_action: bool = False
    timeout_s: float = 30.0
    verifier: str | None = None
    domains: list[str] = Field(default_factory=list)


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["snapshot_excerpt", "text", "url", "screenshot_path", "hash", "count"]
    summary: str = Field(max_length=300)
    ref: str | None = None
    sha256: str | None = None


class ToolOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    data: dict[str, Any] = Field(default_factory=dict)
    evidence: list[Evidence] = Field(default_factory=list)
    pending_action_id: str | None = None
    committed: bool = False


class ToolError(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: ErrorCode
    message: str
    retryable: bool
    details: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tool_call_id: str
    tool_name: str
    ok: bool
    outcome: Outcome
    output: ToolOutput | None = None
    error: ToolError | None = None
    verification: VerificationResult | None = None
    started_at: datetime
    duration_s: float

    def to_llm_content(self) -> str:
        """Compact JSON string <= 1,500 chars for the LLM (INTERFACES §6.1)."""
        evidence_list: list[str] = []
        if self.output:
            evidence_list.extend(ev.summary for ev in self.output.evidence)
        if self.verification:
            evidence_list.extend(ev.summary for ev in self.verification.evidence)

        payload: dict[str, Any] = {
            "ok": self.ok,
            "outcome": self.outcome.value,
            "data": self.output.data if self.output else {},
            "evidence": evidence_list[:5],
            "error": (
                {"code": self.error.code.value, "message": self.error.message[:200]}
                if self.error
                else None
            ),
        }
        rendered = json.dumps(payload, ensure_ascii=False)
        if len(rendered) <= 1500:
            return rendered
        payload["evidence"] = [e[:120] for e in evidence_list[:2]]
        rendered = json.dumps(payload, ensure_ascii=False)
        if len(rendered) <= 1500:
            return rendered
        payload["data"] = {"truncated": True}
        return json.dumps(payload, ensure_ascii=False)[:1500]


class ExecutionContext(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    task_id: str
    tool_call_id: str
    cancel: CancellationToken
    adapters: Adapters
    owner: OwnerChannel
    ledger: ActionLedger
    pending: PendingActionStore
    config: JarvisConfig


@runtime_checkable
class ToolHandler(Protocol):
    async def __call__(self, args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput: ...


@runtime_checkable
class ToolRegistry(Protocol):
    def register(self, spec: ToolSpec, handler: ToolHandler) -> None: ...
    def get(self, name: str) -> tuple[ToolSpec, ToolHandler]: ...
    def llm_tools(self) -> list[LLMToolSpec]: ...
    def names(self) -> list[str]: ...


@runtime_checkable
class ActionExecutor(Protocol):
    async def execute(
        self,
        call: ToolCall,
        ctx: TaskContext,
        ectx_factory: Callable[[ToolCall], ExecutionContext],
    ) -> ToolResult: ...
