from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from jarvis.observability.redaction import Redactor


class RedactingFilter(logging.Filter):
    def __init__(self, redactor: Redactor | None = None) -> None:
        super().__init__()
        self._redactor = redactor or Redactor()

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._redactor.redact_str(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = self._redactor.redact(record.args)
            elif isinstance(record.args, tuple):
                record.args = tuple(self._redactor.redact(a) for a in record.args)
        return True


class JsonLogFormatter(logging.Formatter):
    def __init__(self, redactor: Redactor | None = None) -> None:
        super().__init__()
        self._redactor = redactor or Redactor()

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": self._redactor.redact_str(record.getMessage()),
        }
        if record.exc_info:
            payload["exc"] = self._redactor.redact_str(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def setup_logging(log_dir: Path | str, *, level: int = logging.INFO) -> logging.Logger:
    """Configure rotating JSON debug logging (10 MB x 5) with redaction."""
    dir_path = Path(log_dir)
    dir_path.mkdir(parents=True, exist_ok=True)
    log_file = dir_path / "jarvis.log"

    root = logging.getLogger("jarvis")
    root.setLevel(level)
    root.handlers.clear()

    redactor = Redactor()
    handler = RotatingFileHandler(
        log_file,
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    handler.setFormatter(JsonLogFormatter(redactor))
    handler.addFilter(RedactingFilter(redactor))
    root.addHandler(handler)
    return root
