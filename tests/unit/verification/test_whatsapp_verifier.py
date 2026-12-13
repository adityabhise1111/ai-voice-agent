from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

import pytest
from tests.fakes import (
    FakeBrowserAdapter,
    FakeBrowserState,
    FakeOwnerChannel,
    InMemoryCancellationToken,
    InMemoryLedger,
)

from jarvis.config import JarvisConfig
from jarvis.contracts import (
    Adapters,
    BrowserTarget,
    ExecutionContext,
    Outcome,
    PendingAction,
    VerificationStatus,
    compute_content_sha256,
    normalize_for_compare,
)
from jarvis.safety import RuntimePendingActionStore
from jarvis.skills.whatsapp import WhatsAppMessagePresentVerifier


def _pa(text: str = "Hi Aditya") -> PendingAction:
    now = datetime.now(UTC)
    return PendingAction(
        pending_action_id="pa_v",
        task_id="t1",
        kind="whatsapp_message",
        recipient_id="aditya",
        recipient_display="Aditya",
        content=text,
        content_sha256=compute_content_sha256("aditya", text),
        created_at=now,
        expires_at=now + timedelta(seconds=120),
        state="COMMITTED",
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("snap_text", "pre_fp", "expected_status", "expected_outcome"),
    [
        (
            "- Earlier\n- Hi Aditya",
            {"count": 1, "tail_hashes": ["other"]},
            VerificationStatus.VERIFIED_PRESENT,
            Outcome.VERIFIED,
        ),
        # Older identical message only (count did not increase & newest hash matches pre_fp) -> NOT_OBSERVED
        (
            "- Hi Aditya",
            {
                "count": 1,
                "tail_hashes": [hashlib.sha256(normalize_for_compare("Hi Aditya").encode()).hexdigest()],
            },
            VerificationStatus.NOT_OBSERVED,
            Outcome.INCONCLUSIVE,
        ),
        ("- Something else", {"count": 0, "tail_hashes": []}, VerificationStatus.MISMATCH, Outcome.FAILED),
        ("", {"count": 0, "tail_hashes": []}, VerificationStatus.NOT_OBSERVED, Outcome.INCONCLUSIVE),
    ],
)
async def test_whatsapp_verifier_matrix(
    snap_text: str,
    pre_fp: dict,
    expected_status: VerificationStatus,
    expected_outcome: Outcome,
) -> None:
    browser = FakeBrowserAdapter(
        states={"default": FakeBrowserState(url="https://web.whatsapp.com/", snapshot_text=snap_text)}
    )
    await browser.connect(BrowserTarget(cdp_port=9333), token=InMemoryCancellationToken())
    ctx = ExecutionContext(
        task_id="t1",
        tool_call_id="c1",
        cancel=InMemoryCancellationToken(),
        adapters=Adapters(browser=browser),
        owner=FakeOwnerChannel(),
        ledger=InMemoryLedger(),
        pending=RuntimePendingActionStore(),
        config=JarvisConfig(),
    )
    v = WhatsAppMessagePresentVerifier(wait_s=0.0)
    res = await v.verify(_pa("Hi Aditya"), {"pre_send_fingerprint": pre_fp}, ctx)
    assert res.status == expected_status
    assert res.outcome == expected_outcome
    assert res.spoken_claim_level in {"present", "none"}
