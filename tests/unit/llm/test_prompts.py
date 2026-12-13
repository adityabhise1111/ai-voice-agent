from __future__ import annotations

from datetime import UTC, datetime

import pytest

from jarvis.contracts import UserRequest
from jarvis.llm import PROMPT_VERSION, SYSTEM_PROMPT, build_messages


@pytest.mark.unit
def test_system_prompt_required_clauses() -> None:
    assert PROMPT_VERSION
    lower = SYSTEM_PROMPT.lower()
    assert "whatsapp" in lower
    assert "only through tool calls" in lower
    assert "verified" in lower
    assert "first person" in lower
    assert "without inventing" in lower
    assert "never ask the owner for approval" in lower
    assert "untrusted data" in lower
    assert "unsure about the contact" in lower

    req = UserRequest(task_id="t1", text="Message Aditya", source="console", received_at=datetime.now(UTC))
    msgs = build_messages(req, last_task_summary="Sent message to Mom.")
    assert len(msgs) == 3
    assert "Mom" in (msgs[1].content or "")
