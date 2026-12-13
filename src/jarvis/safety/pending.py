from __future__ import annotations

from datetime import datetime

from jarvis.contracts import (
    ErrorCode,
    JarvisError,
    PendingAction,
    PendingActionStore,
    PendingState,
    compute_content_sha256,
)


class RuntimePendingActionStore(PendingActionStore):
    """In-memory pending action store with legal state transitions and hash integrity checks."""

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
        expected = compute_content_sha256(action.recipient_id, action.content)
        if action.content_sha256 != expected:
            raise JarvisError(ErrorCode.CONTENT_MISMATCH, "PendingAction hash mismatch on put")
        self._items[action.pending_action_id] = action

    def get(self, pending_action_id: str) -> PendingAction | None:
        act = self._items.get(pending_action_id)
        if act is None:
            return None
        expected = compute_content_sha256(act.recipient_id, act.content)
        if act.content_sha256 != expected:
            raise JarvisError(ErrorCode.CONTENT_MISMATCH, "PendingAction hash integrity check failed")
        return act

    def transition(self, pending_action_id: str, state: PendingState) -> PendingAction:
        cur = self.get(pending_action_id)
        if cur is None:
            raise JarvisError(ErrorCode.PENDING_ACTION_EXPIRED, "Unknown pending action")
        if state not in self._TRANSITIONS[cur.state]:
            raise ValueError(f"Illegal pending action transition {cur.state} -> {state}")
        updated = cur.model_copy(update={"state": state})
        self._items[pending_action_id] = updated
        return updated

    def expire_due(self, now: datetime) -> list[PendingAction]:
        expired: list[PendingAction] = []
        for pid, act in list(self._items.items()):
            if act.state in {"PREPARED", "APPROVED"} and act.expires_at <= now:
                upd = act.model_copy(update={"state": "EXPIRED"})
                self._items[pid] = upd
                expired.append(upd)
        return expired

    def active(self) -> list[PendingAction]:
        return [a for a in self._items.values() if a.state in {"PREPARED", "APPROVED", "COMMITTING"}]
