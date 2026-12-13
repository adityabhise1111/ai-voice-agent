from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from tests.fakes import FakeOwnerChannel, InMemoryCancellationToken

from jarvis.config import JarvisConfig
from jarvis.contracts import (
    ErrorCode,
    JarvisError,
    OwnerReply,
    PendingAction,
    RiskLevel,
    SideEffect,
    ToolSpec,
    compute_content_sha256,
)
from jarvis.safety import ApprovalMatcher, RuntimeApprovalManager, build_approval_request


@pytest.mark.unit
@pytest.mark.parametrize(
    ("utterance", "expected"),
    [
        ("Yes!", "APPROVED"),
        ("yeah", "APPROVED"),
        ("Yep.", "APPROVED"),
        ("send", "APPROVED"),
        ("Send it!", "APPROVED"),
        ("confirm", "APPROVED"),
        ("go ahead", "APPROVED"),
        ("do it", "APPROVED"),
        ("okay, send it", "APPROVED"),
        ("yes send it", "APPROVED"),
        ("ok", "APPROVED"),
        ("okay", "APPROVED"),
        ("approve", "APPROVED"),
        ("i approve", "APPROVED"),
        ("yes i aprove", "APPROVED"),
        ("yes send", "APPROVED"),
        ("no", "DENIED"),
        ("Nope!", "DENIED"),
        ("cancel", "DENIED"),
        ("stop", "DENIED"),
        ("don't", "DENIED"),
        ("do not", "DENIED"),
        ("never mind", "DENIED"),
        ("abort", "DENIED"),
        ("change", "EDIT_REQUESTED"),
        ("edit", "EDIT_REQUESTED"),
        ("rewrite", "EDIT_REQUESTED"),
        ("yes no maybe", "UNCLEAR"),
        ("I think you should probably wait", "UNCLEAR"),
        ("", "UNCLEAR"),
    ],
)
def test_approval_matcher_table(utterance: str, expected: str) -> None:
    assert ApprovalMatcher.match(utterance) == expected


@pytest.mark.unit
async def test_approval_manager_reprompt_single_use_and_edit() -> None:
    cfg = JarvisConfig()
    now = datetime.now(UTC)
    pending = PendingAction(
        pending_action_id="pa_1",
        task_id="t1",
        kind="whatsapp_message",
        recipient_id="aditya",
        recipient_display="Aditya Bhise",
        content="See you at 2 PM.",
        content_sha256=compute_content_sha256("aditya", "See you at 2 PM."),
        created_at=now,
        expires_at=now + timedelta(seconds=120),
        state="PREPARED",
        skill_state={"recipient_detail": "individual chat"},
    )
    spec = ToolSpec(
        name="whatsapp_send_prepared",
        description="send",
        parameters={"type": "object", "properties": {}, "additionalProperties": False},
        risk=RiskLevel.L2_COMMIT,
        side_effect=SideEffect.EXTERNAL,
        tier="skill",
        idempotent=False,
        requires_pending_action=True,
    )
    req = build_approval_request(pending, spec, cfg, now=now)
    assert "Aditya Bhise" in req.spoken_prompt
    assert "See you at 2 PM." in req.spoken_prompt

    mgr = RuntimeApprovalManager(max_reprompts=1)
    owner = FakeOwnerChannel(
        replies=[OwnerReply(text="hmm maybe", via="voice"), OwnerReply(text="yes", via="voice")]
    )
    dec = await mgr.request(req, owner, InMemoryCancellationToken())
    assert dec.status == "APPROVED"
    assert dec.content_sha256 == req.content_sha256
    assert len(owner.said) == 2

    with pytest.raises(JarvisError) as exc_info:
        await mgr.request(req, owner, InMemoryCancellationToken())
    assert exc_info.value.code == ErrorCode.DUPLICATE_ACTION
