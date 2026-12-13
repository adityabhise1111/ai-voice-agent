from __future__ import annotations

import pytest

from jarvis.agent import DID_NOT_CATCH, SpokenTemplates
from jarvis.agent.spoken_templates import ERROR_TEMPLATES
from jarvis.contracts import ErrorCode, Outcome, VerificationResult, VerificationStatus


@pytest.mark.unit
def test_spoken_templates_cover_all_error_codes() -> None:
    assert set(ERROR_TEMPLATES.keys()) == set(ErrorCode)
    for code in ErrorCode:
        assert SpokenTemplates.for_error(code)
    assert "nothing was sent" in SpokenTemplates.for_error(ErrorCode.CANCELLED).lower()
    assert (
        "may already have been sent"
        in SpokenTemplates.for_error(ErrorCode.CANCELLED, commit_possible=True).lower()
    )
    assert DID_NOT_CATCH == "I didn't catch that."


@pytest.mark.unit
def test_spoken_templates_verification_levels() -> None:
    for status, outcome in [
        (VerificationStatus.VERIFIED_PRESENT, Outcome.VERIFIED),
        (VerificationStatus.OBSERVED_PENDING, Outcome.INCONCLUSIVE),
        (VerificationStatus.OBSERVED_SENT, Outcome.VERIFIED),
        (VerificationStatus.OBSERVED_DELIVERED, Outcome.VERIFIED),
        (VerificationStatus.OBSERVED_READ, Outcome.VERIFIED),
        (VerificationStatus.NOT_OBSERVED, Outcome.INCONCLUSIVE),
        (VerificationStatus.MISMATCH, Outcome.FAILED),
        (VerificationStatus.INCONCLUSIVE, Outcome.INCONCLUSIVE),
    ]:
        v = VerificationResult(
            status=status,
            outcome=outcome,
            expected_sha256="abc",
            waited_s=0.1,
            spoken_claim_level="present",
        )
        assert SpokenTemplates.for_verification(v, recipient="Aditya")


@pytest.mark.unit
def test_spoken_templates_for_tool_result_outcomes() -> None:
    from datetime import UTC, datetime

    from jarvis.contracts import ToolError, ToolResult

    now = datetime.now(UTC)
    for outcome in [
        Outcome.VERIFIED,
        Outcome.CANCELLED,
        Outcome.DENIED,
        Outcome.INCONCLUSIVE,
        Outcome.FAILED,
    ]:
        tr = ToolResult(
            tool_call_id="c1",
            tool_name="t",
            ok=(outcome == Outcome.VERIFIED),
            outcome=outcome,
            started_at=now,
            duration_s=0.01,
        )
        assert SpokenTemplates.for_tool_result(tr)

    err_tr = ToolResult(
        tool_call_id="c2",
        tool_name="t",
        ok=False,
        outcome=Outcome.CANCELLED,
        error=ToolError(
            code=ErrorCode.CANCELLED,
            message="cancelled",
            retryable=False,
            details={"commit_possible": True},
        ),
        started_at=now,
        duration_s=0.01,
    )
    assert "may already have been sent" in SpokenTemplates.for_tool_result(err_tr).lower()
