from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from jarvis.observability import AuditWriter, Redactor, setup_logging


@pytest.mark.unit
def test_redactor_patterns_and_false_positives() -> None:
    r = Redactor()
    canary = "sk-ant-canary1234567890abcdef"
    out = r.redact(
        {
            "msg": f"Bearer {canary} Authorization: secret_tok_99999",
            "nested": [{"cookie": "session=abc123456789"}],
            "person": "Aditya Bhise",
            "ordinary": "Can we meet at 2 PM?",
        }
    )
    assert canary not in json.dumps(out)
    assert out["nested"][0]["cookie"] == "[REDACTED]"
    assert out["person"] == "Aditya Bhise"
    assert out["ordinary"] == "Can we meet at 2 PM?"


@pytest.mark.unit
def test_audit_writer_seq_redaction_and_newline_injection(tmp_path: Path) -> None:
    audit_path = tmp_path / "audit.jsonl"
    writer = AuditWriter(audit_path, run_id="run_1", log_message_bodies=False)
    e1 = writer.write("transcript", {"text": 'line1\n{"fake":true}', "api_key": "sk-1234567890abcdef"})
    e2 = writer.write("approval_request", {"exact_content": "Secret body text"})
    assert e1.seq == 1
    assert e2.seq == 2

    lines = audit_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    d1 = json.loads(lines[0])
    d2 = json.loads(lines[1])
    assert d1["data"]["api_key"] == "[REDACTED]"
    assert "Secret body text" not in lines[1]
    assert d2["data"]["exact_content"]["len"] == len("Secret body text")
    assert "sha256" in d2["data"]["exact_content"]


@pytest.mark.unit
def test_logging_redaction_canary(tmp_path: Path) -> None:
    log = setup_logging(tmp_path, level=logging.INFO)
    canary = "sk-live-canary9876543210xyz"
    log.info("Calling provider with %s", canary)
    log.info("Connecting ws://user:pass1234@127.0.0.1:9333/devtools")
    for h in list(log.handlers):
        h.flush()
        h.close()
    log.handlers.clear()
    content = (tmp_path / "jarvis.log").read_text(encoding="utf-8")
    assert canary not in content
    assert "pass1234" not in content
