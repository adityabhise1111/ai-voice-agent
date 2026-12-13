from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, Literal

from tests.fakes.clock import FakeClock

from jarvis.contracts import (
    ActionLedger,
    CancellationToken,
    ErrorCode,
    JarvisError,
    KillSwitch,
    LedgerBegin,
    LedgerRecord,
    LedgerState,
    PendingAction,
    PendingActionStore,
    PendingState,
    new_id,
)


class InMemoryCancellationToken(CancellationToken):
    def __init__(self) -> None:
        self._cancelled = False
        self._reason: str | None = None
        self._callbacks: list[Callable[[], None]] = []

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    @property
    def reason(self) -> str | None:
        return self._reason

    def cancel(self, reason: str) -> None:
        if self._cancelled:
            return
        self._cancelled = True
        self._reason = reason
        for cb in list(self._callbacks):
            cb()

    def raise_if_cancelled(self) -> None:
        if self._cancelled:
            raise JarvisError(ErrorCode.CANCELLED, self._reason or "Cancelled")

    def on_cancel(self, cb: Callable[[], None]) -> None:
        if self._cancelled:
            cb()
            return
        self._callbacks.append(cb)


class FakeKillSwitch(KillSwitch):
    def __init__(self) -> None:
        self._token: CancellationToken | None = None
        self.trips: list[str] = []

    def trip(self, source: Literal["hotkey", "cli", "voice"]) -> None:
        self.trips.append(source)
        if self._token is not None:
            self._token.cancel(f"killswitch:{source}")

    def bind_task(self, token: CancellationToken) -> None:
        self._token = token

    def unbind_task(self) -> None:
        self._token = None

    def active_token(self) -> CancellationToken | None:
        return self._token


class InMemoryLedger(ActionLedger):
    def __init__(self, clock: FakeClock | None = None, duplicate_window_s: int = 600) -> None:
        self._clock = clock or FakeClock()
        self._duplicate_window_s = duplicate_window_s
        self.records: list[LedgerRecord] = []

    def begin(self, key: str, **meta: Any) -> LedgerBegin:
        now = self._clock.now()
        cutoff = now - timedelta(seconds=self._duplicate_window_s)
        blocking_states = {
            LedgerState.EXECUTING,
            LedgerState.COMMITTED_UNVERIFIED,
            LedgerState.VERIFIED,
            LedgerState.INCONCLUSIVE,
        }
        latest_by_key: dict[str, LedgerRecord] = {}
        for rec in self.records:
            latest_by_key[rec.idempotency_key] = rec
        existing = latest_by_key.get(key)
        if existing and existing.ts >= cutoff and existing.state in blocking_states:
            raise JarvisError(ErrorCode.DUPLICATE_ACTION, "Duplicate action within window")

        rec_id = new_id()
        rec = LedgerRecord(
            record_id=rec_id,
            idempotency_key=key,
            task_id=str(meta.get("task_id", "task_unknown")),
            tool_name=str(meta.get("tool_name", "unknown")),
            state=LedgerState.EXECUTING,
            content_sha256=meta.get("content_sha256"),
            recipient_id=meta.get("recipient_id"),
            ts=now,
            note=meta.get("note"),
        )
        self.records.append(rec)
        return LedgerBegin(key=key, record_id=rec_id, started=True)

    def transition(self, key: str, state: LedgerState, note: str | None = None) -> None:
        last = next((r for r in reversed(self.records) if r.idempotency_key == key), None)
        if last is None:
            raise KeyError(f"Unknown ledger key: {key}")
        self.records.append(
            LedgerRecord(
                record_id=new_id(),
                idempotency_key=key,
                task_id=last.task_id,
                tool_name=last.tool_name,
                state=state,
                content_sha256=last.content_sha256,
                recipient_id=last.recipient_id,
                ts=self._clock.now(),
                note=note,
            )
        )

    def recent(self, window_s: int) -> list[LedgerRecord]:
        cutoff = self._clock.now() - timedelta(seconds=window_s)
        return [r for r in self.records if r.ts >= cutoff]

    def recover_on_startup(self) -> list[LedgerRecord]:
        latest: dict[str, LedgerRecord] = {}
        for rec in self.records:
            latest[rec.idempotency_key] = rec
        recovered: list[LedgerRecord] = []
        for key, rec in latest.items():
            if rec.state in {LedgerState.EXECUTING, LedgerState.COMMITTED_UNVERIFIED}:
                self.transition(key, LedgerState.INCONCLUSIVE, note="startup_recovery")
                recovered.append(self.records[-1])
        return recovered


class InMemoryPendingActionStore(PendingActionStore):
    _TRANSITIONS: dict[PendingState, set[PendingState]] = {
        "PREPARED": {"APPROVED", "CANCELLED", "EXPIRED"},
        "APPROVED": {"COMMITTING", "CANCELLED", "EXPIRED"},
        "COMMITTING": {"COMMITTED", "CANCELLED", "EXPIRED"},
        "COMMITTED": set(),
        "CANCELLED": set(),
        "EXPIRED": set(),
    }

    def __init__(self) -> None:
        self._items: dict[str, PendingAction] = {}

    def put(self, action: PendingAction) -> None:
        self._items[action.pending_action_id] = action

    def get(self, pending_action_id: str) -> PendingAction | None:
        return self._items.get(pending_action_id)

    def transition(self, pending_action_id: str, state: PendingState) -> PendingAction:
        cur = self._items.get(pending_action_id)
        if cur is None:
            raise JarvisError(ErrorCode.PENDING_ACTION_EXPIRED, "Unknown pending action")
        allowed = self._TRANSITIONS[cur.state]
        if state not in allowed:
            raise ValueError(f"Illegal pending state transition {cur.state} -> {state}")
        updated = cur.model_copy(update={"state": state})
        self._items[pending_action_id] = updated
        return updated

    def expire_due(self, now: datetime) -> list[PendingAction]:
        expired: list[PendingAction] = []
        for pid, act in list(self._items.items()):
            if act.state in {"PREPARED", "APPROVED"} and act.expires_at <= now:
                self._items[pid] = act.model_copy(update={"state": "EXPIRED"})
                expired.append(self._items[pid])
        return expired

    def active(self) -> list[PendingAction]:
        return [a for a in self._items.values() if a.state in {"PREPARED", "APPROVED", "COMMITTING"}]
