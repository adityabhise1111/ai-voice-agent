from __future__ import annotations

import pytest
from tests.fakes import FakeClock, InMemoryLedger

from jarvis.contracts import ActionLedger, ErrorCode, JarvisError, LedgerState


@pytest.fixture
def ledger() -> ActionLedger:
    return InMemoryLedger(clock=FakeClock(), duplicate_window_s=600)


@pytest.mark.contract
def test_ledger_begin_duplicate_and_recovery(ledger: ActionLedger) -> None:
    b = ledger.begin("k1", task_id="t1", tool_name="whatsapp_send_prepared")
    assert b.started is True
    with pytest.raises(JarvisError) as exc_info:
        ledger.begin("k1", task_id="t2", tool_name="whatsapp_send_prepared")
    assert exc_info.value.code == ErrorCode.DUPLICATE_ACTION

    recovered = ledger.recover_on_startup()
    assert len(recovered) == 1
    assert recovered[0].state == LedgerState.INCONCLUSIVE
