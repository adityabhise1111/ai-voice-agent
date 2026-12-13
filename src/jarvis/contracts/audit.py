from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

AuditKind = Literal[
    "wake",
    "transcript",
    "llm_request",
    "llm_response",
    "tool_call",
    "policy",
    "approval_request",
    "approval_decision",
    "ledger",
    "adapter_command",
    "verification",
    "speech",
    "error",
    "cancel",
    "startup",
    "shutdown",
]


class AuditEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ts: datetime
    run_id: str
    task_id: str | None = None
    seq: int
    kind: AuditKind
    data: dict[str, Any] = Field(default_factory=dict)
