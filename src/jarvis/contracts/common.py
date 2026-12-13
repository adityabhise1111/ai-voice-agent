from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any


class RiskLevel(StrEnum):
    L0_READ = "L0_READ"
    L1_INTERACT = "L1_INTERACT"
    L2_COMMIT = "L2_COMMIT"
    L3_DESTRUCTIVE = "L3_DESTRUCTIVE"


class SideEffect(StrEnum):
    NONE = "NONE"
    LOCAL_UI = "LOCAL_UI"
    EXTERNAL = "EXTERNAL"
    LOCAL_DATA = "LOCAL_DATA"


class Outcome(StrEnum):
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"
    INCONCLUSIVE = "INCONCLUSIVE"
    CANCELLED = "CANCELLED"
    DENIED = "DENIED"


class ErrorCode(StrEnum):
    INVALID_TOOL = "INVALID_TOOL"
    INVALID_ARGS = "INVALID_ARGS"
    POLICY_DENIED = "POLICY_DENIED"
    APPROVAL_DENIED = "APPROVAL_DENIED"
    APPROVAL_TIMEOUT = "APPROVAL_TIMEOUT"
    CANCELLED = "CANCELLED"
    ADAPTER_UNAVAILABLE = "ADAPTER_UNAVAILABLE"
    BROWSER_NOT_CONNECTED = "BROWSER_NOT_CONNECTED"
    NOT_LOGGED_IN = "NOT_LOGGED_IN"
    DOMAIN_NOT_ALLOWED = "DOMAIN_NOT_ALLOWED"
    ELEMENT_NOT_FOUND = "ELEMENT_NOT_FOUND"
    AMBIGUOUS_TARGET = "AMBIGUOUS_TARGET"
    STALE_REF = "STALE_REF"
    ACTION_BLOCKED = "ACTION_BLOCKED"
    TIMEOUT = "TIMEOUT"
    DUPLICATE_ACTION = "DUPLICATE_ACTION"
    PENDING_ACTION_EXPIRED = "PENDING_ACTION_EXPIRED"
    CONTENT_MISMATCH = "CONTENT_MISMATCH"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"
    VERIFICATION_INCONCLUSIVE = "VERIFICATION_INCONCLUSIVE"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    INTERNAL = "INTERNAL"


class JarvisError(Exception):
    """Typed runtime error.

    Convention (A-04 / CR-06): If a commit-phase handler raises after a send
    action may have been issued, it sets ``details["commit_possible"] = True``
    so the executor records ``COMMITTED_UNVERIFIED`` and runs verification
    read-only without retrying.
    """

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details: dict[str, Any] = dict(details) if details is not None else {}


def new_id() -> str:
    """Return a lowercase UUID4 hex string (CR-13)."""
    return uuid.uuid4().hex
