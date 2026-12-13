from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Callable
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from jarvis.contracts.common import RiskLevel

if TYPE_CHECKING:
    from jarvis.contracts.tasks import TaskContext
    from jarvis.contracts.tools import ToolSpec
    from jarvis.contracts.voice import OwnerChannel


class PolicyDecision(StrEnum):
    ALLOW = "ALLOW"
    REQUIRE_APPROVAL = "REQUIRE_APPROVAL"
    DENY = "DENY"


class PolicyResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    decision: PolicyDecision
    reason: str
    rule_id: str | None = None


@runtime_checkable
class PolicyEngine(Protocol):
    def evaluate(self, spec: ToolSpec, args: dict[str, Any], ctx: TaskContext) -> PolicyResult: ...


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    approval_id: str
    task_id: str
    tool_name: str
    risk: RiskLevel
    title: str
    recipient_display: str
    recipient_detail: str | None = None
    exact_content: str
    content_sha256: str
    spoken_prompt: str
    expires_at: datetime


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    approval_id: str
    status: Literal["APPROVED", "DENIED", "TIMEOUT", "CANCELLED", "UNCLEAR", "EDIT_REQUESTED"]
    via: Literal["voice", "console"]
    raw_reply: str | None = None
    decided_at: datetime
    content_sha256: str


@runtime_checkable
class ApprovalManager(Protocol):
    async def request(
        self, req: ApprovalRequest, owner: OwnerChannel, token: CancellationToken
    ) -> ApprovalDecision: ...


PendingState = Literal["PREPARED", "APPROVED", "COMMITTING", "COMMITTED", "CANCELLED", "EXPIRED"]


class PendingAction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    pending_action_id: str
    task_id: str
    kind: Literal["whatsapp_message"]
    recipient_id: str
    recipient_display: str
    content: str
    content_sha256: str
    created_at: datetime
    expires_at: datetime
    state: PendingState
    skill_state: dict[str, Any] = Field(default_factory=dict)


@runtime_checkable
class PendingActionStore(Protocol):
    def put(self, action: PendingAction) -> None: ...
    def get(self, pending_action_id: str) -> PendingAction | None: ...
    def transition(self, pending_action_id: str, state: PendingState) -> PendingAction: ...
    def expire_due(self, now: datetime) -> list[PendingAction]: ...
    def active(self) -> list[PendingAction]: ...


class LedgerState(StrEnum):
    INTENDED = "INTENDED"
    EXECUTING = "EXECUTING"
    COMMITTED_UNVERIFIED = "COMMITTED_UNVERIFIED"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"
    INCONCLUSIVE = "INCONCLUSIVE"
    CANCELLED = "CANCELLED"


class LedgerRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    record_id: str
    idempotency_key: str
    task_id: str
    tool_name: str
    state: LedgerState
    content_sha256: str | None = None
    recipient_id: str | None = None
    ts: datetime
    note: str | None = None


class LedgerBegin(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    record_id: str
    started: bool


@runtime_checkable
class ActionLedger(Protocol):
    def begin(self, key: str, **meta: Any) -> LedgerBegin: ...
    def transition(self, key: str, state: LedgerState, note: str | None = None) -> None: ...
    def recent(self, window_s: int) -> list[LedgerRecord]: ...
    def recover_on_startup(self) -> list[LedgerRecord]: ...


@runtime_checkable
class CancellationToken(Protocol):
    @property
    def cancelled(self) -> bool: ...
    def cancel(self, reason: str) -> None: ...
    def raise_if_cancelled(self) -> None: ...
    def on_cancel(self, cb: Callable[[], None]) -> None: ...


@runtime_checkable
class KillSwitch(Protocol):
    def trip(self, source: Literal["hotkey", "cli", "voice"]) -> None: ...
    def bind_task(self, token: CancellationToken) -> None: ...
    def unbind_task(self) -> None: ...
    def active_token(self) -> CancellationToken | None: ...


def canonical_content(text: str) -> str:
    """Canonicalize message content for content_sha256 (CR-05).

    NFC-normalized, CRLF/CR -> LF, trailing spaces per line stripped,
    leading/trailing blank lines stripped.
    """
    normalized = unicodedata.normalize("NFC", text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip(" \t") for line in normalized.split("\n")]
    while lines and lines[0] == "":
        lines.pop(0)
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def compute_content_sha256(recipient_id: str, content: str) -> str:
    """Compute SHA-256 over UTF-8 of ``recipient_id + '\\x00' + canonical_content(content)``."""
    payload = f"{recipient_id}\x00{canonical_content(content)}".encode()
    return hashlib.sha256(payload).hexdigest()


def normalize_for_compare(text: str) -> str:
    """Normalize text for composer equality check (CR-05): NFC, collapse whitespace, trim."""
    normalized = unicodedata.normalize("NFC", text)
    return re.sub(r"\s+", " ", normalized).strip()
