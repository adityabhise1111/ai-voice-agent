from __future__ import annotations

from datetime import UTC, datetime, timedelta


class FakeClock:
    """Controllable clock for deterministic TTL, timeout, and ledger tests."""

    def __init__(self, initial: datetime | None = None) -> None:
        self._now = initial or datetime(2026, 12, 13, 12, 0, 0, tzinfo=UTC)
        self._monotonic = 1000.0

    def now(self) -> datetime:
        return self._now

    def monotonic(self) -> float:
        return self._monotonic

    def advance(self, seconds: float) -> datetime:
        self._now = self._now + timedelta(seconds=seconds)
        self._monotonic += seconds
        return self._now
