from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from jarvis.contracts.common import Outcome

if TYPE_CHECKING:
    from jarvis.contracts.safety import PendingAction
    from jarvis.contracts.tools import Evidence, ExecutionContext


class VerificationStatus(StrEnum):
    VERIFIED_PRESENT = "VERIFIED_PRESENT"
    OBSERVED_PENDING = "OBSERVED_PENDING"
    OBSERVED_SENT = "OBSERVED_SENT"
    OBSERVED_DELIVERED = "OBSERVED_DELIVERED"
    OBSERVED_READ = "OBSERVED_READ"
    NOT_OBSERVED = "NOT_OBSERVED"
    MISMATCH = "MISMATCH"
    INCONCLUSIVE = "INCONCLUSIVE"


class VerificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: VerificationStatus
    outcome: Outcome
    expected_sha256: str
    observed_sha256: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    waited_s: float
    notes: str | None = None
    spoken_claim_level: Literal["none", "present", "sent", "delivered", "read"]


@runtime_checkable
class Verifier(Protocol):
    name: str

    async def verify(
        self, pending: PendingAction, pre: dict[str, Any], ctx: ExecutionContext
    ) -> VerificationResult: ...
