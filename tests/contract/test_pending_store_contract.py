from __future__ import annotations

from datetime import timedelta

import pytest
from tests.fakes import FakeClock, InMemoryPendingActionStore

from jarvis.contracts import PendingAction, PendingActionStore, compute_content_sha256


@pytest.fixture
def pending_store() -> PendingActionStore:
    return InMemoryPendingActionStore()


@pytest.mark.contract
def test_pending_store_lifecycle_and_expiry(pending_store: PendingActionStore) -> None:
    clk = FakeClock()
    now = clk.now()
    act = PendingAction(
        pending_action_id="pa_1",
        task_id="t1",
        kind="whatsapp_message",
        recipient_id="aditya",
        recipient_display="Aditya",
        content="Hi",
        content_sha256=compute_content_sha256("aditya", "Hi"),
        created_at=now,
        expires_at=now + timedelta(seconds=120),
        state="PREPARED",
    )
    pending_store.put(act)
    assert len(pending_store.active()) == 1
    approved = pending_store.transition("pa_1", "APPROVED")
    assert approved.state == "APPROVED"

    clk.advance(121)
    expired = pending_store.expire_due(clk.now())
    assert len(expired) == 1
    assert expired[0].state == "EXPIRED"
    assert pending_store.active() == []
