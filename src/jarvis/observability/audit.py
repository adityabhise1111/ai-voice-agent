from __future__ import annotations

import contextlib
import hashlib
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jarvis.contracts import AuditEvent, AuditKind
from jarvis.observability.redaction import Redactor

_MESSAGE_BODY_KEYS = frozenset({"body", "message", "content", "exact_content"})


class AuditWriter:
    """Append-only JSONL audit log writer with monotonic seq and redaction."""

    def __init__(
        self,
        path: Path | str,
        *,
        run_id: str,
        log_message_bodies: bool = False,
        redactor: Redactor | None = None,
    ) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._run_id = run_id
        self._log_message_bodies = log_message_bodies
        self._redactor = redactor or Redactor()
        self._seq = 0
        self._lock = threading.Lock()
        self._listeners: list[Callable[[AuditEvent], None]] = []

    def add_listener(self, cb: Callable[[AuditEvent], None]) -> None:
        with self._lock:
            self._listeners.append(cb)

    def _scrub_data(self, data: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in data.items():
            if not self._log_message_bodies and k in _MESSAGE_BODY_KEYS and isinstance(v, str):
                out[k] = {
                    "sha256": hashlib.sha256(v.encode("utf-8")).hexdigest(),
                    "len": len(v),
                }
            elif isinstance(v, dict):
                out[k] = self._scrub_data(v)
            else:
                out[k] = v
        redacted = self._redactor.redact(out)
        return dict(redacted) if isinstance(redacted, dict) else out

    def write(
        self,
        kind: AuditKind,
        data: dict[str, Any] | None = None,
        *,
        task_id: str | None = None,
    ) -> AuditEvent:
        clean_data = self._scrub_data(data or {})
        with self._lock:
            self._seq += 1
            event = AuditEvent(
                ts=datetime.now(UTC),
                run_id=self._run_id,
                task_id=task_id,
                seq=self._seq,
                kind=kind,
                data=clean_data,
            )
            line = event.model_dump_json() + "\n"
            with self._path.open("a", encoding="utf-8") as f:
                f.write(line)
                f.flush()
            listeners = list(self._listeners)
        for cb in listeners:
            with contextlib.suppress(Exception):
                cb(event)
        return event
