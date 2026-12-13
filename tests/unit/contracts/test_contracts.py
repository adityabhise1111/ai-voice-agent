from __future__ import annotations

import pytest
from pydantic import ValidationError

import jarvis.contracts as contracts
from jarvis.contracts import (
    CONTRACT_VERSION,
    ErrorCode,
    JarvisError,
    Outcome,
    RiskLevel,
    SideEffect,
    ToolCall,
    VerificationStatus,
    canonical_content,
    compute_content_sha256,
    new_id,
    normalize_for_compare,
)


@pytest.mark.unit
def test_contract_version_and_all_exports() -> None:
    assert CONTRACT_VERSION == "1.1.0"
    for name in contracts.__all__:
        assert hasattr(contracts, name), f"Missing export: {name}"


@pytest.mark.unit
def test_extra_forbid_on_models() -> None:
    with pytest.raises(ValidationError):
        ToolCall(id="1", name="x", arguments={}, extra_field=123)  # type: ignore[call-arg]


@pytest.mark.unit
def test_enum_completeness() -> None:
    assert {e.value for e in RiskLevel} == {
        "L0_READ",
        "L1_INTERACT",
        "L2_COMMIT",
        "L3_DESTRUCTIVE",
    }
    assert {e.value for e in SideEffect} == {"NONE", "LOCAL_UI", "EXTERNAL", "LOCAL_DATA"}
    assert {e.value for e in Outcome} == {
        "VERIFIED",
        "FAILED",
        "INCONCLUSIVE",
        "CANCELLED",
        "DENIED",
    }
    assert len(ErrorCode) == 22
    assert len(VerificationStatus) == 8


@pytest.mark.unit
def test_hash_canonicalization_stability() -> None:
    h1 = compute_content_sha256("aditya", "\n\nHello   \r\nWorld\t \n\n")
    h2 = compute_content_sha256("aditya", "Hello\nWorld")
    assert h1 == h2

    # Different recipient changes hash
    h3 = compute_content_sha256("other", "Hello\nWorld")
    assert h1 != h3

    # Unicode NFC normalization
    composed = "caf\u00e9"
    decomposed = "cafe\u0301"
    assert canonical_content(composed) == canonical_content(decomposed)
    assert compute_content_sha256("u", composed) == compute_content_sha256("u", decomposed)


@pytest.mark.unit
def test_normalize_for_compare() -> None:
    assert normalize_for_compare("  Hello   \n  world \t ") == "Hello world"


@pytest.mark.unit
def test_jarvis_error_and_new_id() -> None:
    err = JarvisError(ErrorCode.TIMEOUT, "timed out", retryable=True, details={"commit_possible": True})
    assert err.code == ErrorCode.TIMEOUT
    assert err.retryable is True
    assert err.details["commit_possible"] is True
    id1 = new_id()
    id2 = new_id()
    assert len(id1) == 32 and id1 != id2 and id1.islower()
