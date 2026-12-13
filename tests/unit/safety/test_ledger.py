from __future__ import annotations

import multiprocessing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from jarvis.contracts import (
    ErrorCode,
    JarvisError,
    LedgerRecord,
    LedgerState,
    PendingAction,
    compute_content_sha256,
)
from jarvis.safety import JsonlActionLedger, RuntimePendingActionStore, compute_idempotency_key


def _mp_worker(ledger_path: str, idx: int) -> None:
    ledger = JsonlActionLedger(ledger_path)
    key = f"k_{idx}"
    ledger.begin(key, task_id=f"t_{idx}", tool_name="whatsapp_send_prepared")
    ledger.transition(key, LedgerState.VERIFIED)


@pytest.mark.unit
def test_jsonl_ledger_lifecycle_corrupt_line_and_recovery(tmp_path: Path) -> None:
    p = tmp_path / "ledger.jsonl"
    ledger = JsonlActionLedger(p, duplicate_window_seconds=600)
    k = compute_idempotency_key("whatsapp_send_prepared", "aditya", "abc123")
    b = ledger.begin(k, task_id="t1", tool_name="whatsapp_send_prepared", content_sha256="abc123")
    assert b.started is True

    with pytest.raises(JarvisError) as exc_info:
        ledger.begin(k, task_id="t2", tool_name="whatsapp_send_prepared")
    assert exc_info.value.code == ErrorCode.DUPLICATE_ACTION

    # Inject a corrupt line and a stuck record
    with p.open("a", encoding="utf-8") as f:
        f.write("{corrupt json line\n")

    k2 = compute_idempotency_key("whatsapp_send_prepared", "other", "def456")
    ledger.begin(k2, task_id="t3", tool_name="whatsapp_send_prepared")

    recovered = ledger.recover_on_startup()
    assert len(recovered) == 2
    assert all(r.state == LedgerState.INCONCLUSIVE for r in recovered)

    assert len(ledger.recent(600)) >= 2
    with pytest.raises(KeyError):
        ledger.transition("nonexistent_key", LedgerState.FAILED)
    # allow_duplicate permits re-begin
    b2 = ledger.begin(k, task_id="t4", tool_name="whatsapp_send_prepared", allow_duplicate=True)
    assert b2.started is True


@pytest.mark.unit
def test_jsonl_ledger_concurrent_processes(tmp_path: Path) -> None:
    p = tmp_path / "mp_ledger.jsonl"
    ctx = multiprocessing.get_context("spawn")
    procs = [ctx.Process(target=_mp_worker, args=(str(p), i)) for i in range(2)]
    for pr in procs:
        pr.start()
    for pr in procs:
        pr.join(timeout=25)
        assert pr.exitcode == 0

    lines = [ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 4
    for ln in lines:
        LedgerRecord.model_validate_json(ln)


@pytest.mark.unit
def test_pending_action_store_integrity(tmp_path: Path) -> None:
    store = RuntimePendingActionStore()
    now = datetime.now(UTC)
    pa = PendingAction(
        pending_action_id="pa_1",
        task_id="t1",
        kind="whatsapp_message",
        recipient_id="aditya",
        recipient_display="Aditya",
        content="Hello",
        content_sha256=compute_content_sha256("aditya", "Hello"),
        created_at=now,
        expires_at=now + timedelta(seconds=120),
        state="PREPARED",
    )
    store.put(pa)
    assert store.get("pa_1") == pa
    assert len(store.active()) == 1
    approved = store.transition("pa_1", "APPROVED")
    assert approved.state == "APPROVED"
    with pytest.raises(ValueError):
        store.transition("pa_1", "COMMITTED")
    expired = store.expire_due(now + timedelta(seconds=121))
    assert len(expired) == 1 and expired[0].state == "EXPIRED"
    assert store.active() == []
    with pytest.raises(JarvisError):
        store.transition("missing_pa", "CANCELLED")
