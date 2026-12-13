from __future__ import annotations

import hashlib
import logging
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from jarvis.contracts import (
    ActionLedger,
    ErrorCode,
    JarvisError,
    LedgerBegin,
    LedgerRecord,
    LedgerState,
    new_id,
)

logger = logging.getLogger(__name__)

_BLOCKING_STATES = frozenset(
    {
        LedgerState.EXECUTING,
        LedgerState.COMMITTED_UNVERIFIED,
        LedgerState.VERIFIED,
        LedgerState.INCONCLUSIVE,
    }
)

_RETENTION_DAYS = 90


def compute_idempotency_key(
    tool_name: str,
    recipient_id: str,
    content_sha256: str,
    now: datetime | None = None,
) -> str:
    """Compute SECURITY §9 idempotency key (tool || recipient || hash || day_bucket)."""
    dt = now or datetime.now(UTC)
    day_bucket = dt.astimezone(UTC).strftime("%Y-%m-%d")
    raw = f"{tool_name}\x00{recipient_id}\x00{content_sha256}\x00{day_bucket}".encode()
    return hashlib.sha256(raw).hexdigest()


@contextmanager
def _locked_file(lock_path: Path) -> Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as lf:
        if sys.platform == "win32":
            import msvcrt

            deadline = time.monotonic() + 5.0
            while True:
                try:
                    lf.seek(0)
                    msvcrt.locking(lf.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Timed out waiting for ledger lock") from None
                    time.sleep(0.01)
            try:
                yield
            finally:
                lf.seek(0)
                msvcrt.locking(lf.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


class JsonlActionLedger(ActionLedger):
    """Append-only JSONL ActionLedger with cross-process file locking and crash recovery."""

    def __init__(
        self,
        path: Path | str,
        *,
        duplicate_window_seconds: int = 600,
    ) -> None:
        self._path = Path(path)
        self._lock_path = Path(f"{self._path}.lock")
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._duplicate_window_seconds = duplicate_window_seconds

    def _read_all_unlocked(self) -> list[LedgerRecord]:
        if not self._path.exists():
            return []
        records: list[LedgerRecord] = []
        with self._path.open("r", encoding="utf-8") as f:
            for line_no, raw in enumerate(f, start=1):
                line = raw.strip()
                if not line:
                    continue
                try:
                    records.append(LedgerRecord.model_validate_json(line))
                except Exception as exc:
                    logger.warning("Skipping corrupt ledger line %d: %s", line_no, exc)
        return records

    def _append_unlocked(self, rec: LedgerRecord) -> None:
        with self._path.open("a", encoding="utf-8") as f:
            f.write(rec.model_dump_json() + "\n")
            f.flush()

    def begin(self, key: str, **meta: Any) -> LedgerBegin:
        now = datetime.now(UTC)
        cutoff = now - timedelta(seconds=self._duplicate_window_seconds)
        with _locked_file(self._lock_path):
            records = self._read_all_unlocked()
            latest: LedgerRecord | None = None
            for r in records:
                if r.idempotency_key == key:
                    latest = r
            if (
                latest is not None
                and latest.ts >= cutoff
                and latest.state in _BLOCKING_STATES
                and not meta.get("allow_duplicate", False)
            ):
                raise JarvisError(
                    ErrorCode.DUPLICATE_ACTION,
                    "Duplicate action within duplicate window",
                    details={"idempotency_key": key, "state": latest.state.value},
                )

            rec_id = new_id()
            rec = LedgerRecord(
                record_id=rec_id,
                idempotency_key=key,
                task_id=str(meta.get("task_id", "unknown")),
                tool_name=str(meta.get("tool_name", "unknown")),
                state=LedgerState.EXECUTING,
                content_sha256=meta.get("content_sha256"),
                recipient_id=meta.get("recipient_id"),
                ts=now,
                note=meta.get("note"),
            )
            self._append_unlocked(rec)
            return LedgerBegin(key=key, record_id=rec_id, started=True)

    def transition(self, key: str, state: LedgerState, note: str | None = None) -> None:
        with _locked_file(self._lock_path):
            records = self._read_all_unlocked()
            last = next((r for r in reversed(records) if r.idempotency_key == key), None)
            if last is None:
                raise KeyError(f"Unknown ledger key: {key}")
            rec = LedgerRecord(
                record_id=new_id(),
                idempotency_key=key,
                task_id=last.task_id,
                tool_name=last.tool_name,
                state=state,
                content_sha256=last.content_sha256,
                recipient_id=last.recipient_id,
                ts=datetime.now(UTC),
                note=note,
            )
            self._append_unlocked(rec)

    def recent(self, window_s: int) -> list[LedgerRecord]:
        cutoff = datetime.now(UTC) - timedelta(seconds=window_s)
        with _locked_file(self._lock_path):
            return [r for r in self._read_all_unlocked() if r.ts >= cutoff]

    def recover_on_startup(self) -> list[LedgerRecord]:
        now = datetime.now(UTC)
        retention_cutoff = now - timedelta(days=_RETENTION_DAYS)
        recovered: list[LedgerRecord] = []
        with _locked_file(self._lock_path):
            records = self._read_all_unlocked()
            kept = [r for r in records if r.ts >= retention_cutoff]
            if len(kept) != len(records):
                with self._path.open("w", encoding="utf-8") as f:
                    for r in kept:
                        f.write(r.model_dump_json() + "\n")
                    f.flush()

            latest_by_key: dict[str, LedgerRecord] = {}
            for r in kept:
                latest_by_key[r.idempotency_key] = r

            for key, rec in latest_by_key.items():
                if rec.state in {LedgerState.EXECUTING, LedgerState.COMMITTED_UNVERIFIED}:
                    upd = LedgerRecord(
                        record_id=new_id(),
                        idempotency_key=key,
                        task_id=rec.task_id,
                        tool_name=rec.tool_name,
                        state=LedgerState.INCONCLUSIVE,
                        content_sha256=rec.content_sha256,
                        recipient_id=rec.recipient_id,
                        ts=now,
                        note="startup_recovery",
                    )
                    self._append_unlocked(upd)
                    recovered.append(upd)
        return recovered
