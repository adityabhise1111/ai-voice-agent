from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from jarvis.app import JarvisApp
from jarvis.config import JarvisConfig


@pytest.mark.integration
async def test_provider_swap_openrouter_vs_nvidia_without_orchestrator_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TEST_KEY", "sk-test-swap")
    or_fix = json.loads(Path("tests/fixtures/llm/nvidia_text_reply.json").read_text(encoding="utf-8"))
    nv_fix = json.loads(Path("tests/fixtures/llm/nvidia_text_reply.json").read_text(encoding="utf-8"))

    for base_url, fix in [
        ("https://openrouter.ai/api/v1", or_fix),
        ("https://integrate.api.nvidia.com/v1", nv_fix),
    ]:
        cfg = JarvisConfig()
        cfg.general.log_dir = str(tmp_path / "logs")
        cfg.general.audit_log = str(tmp_path / "audit.jsonl")
        cfg.general.ledger_path = str(tmp_path / "ledger.jsonl")
        cfg.llm.base_url = base_url
        cfg.llm.api_key_env = "TEST_KEY"

        app = JarvisApp(
            cfg,
            console_only=True,
            transport=httpx.MockTransport(lambda r, f=fix: httpx.Response(200, json=f)),
        )
        reply = await app.handle_text("Hello Jarvis")
        assert reply == "I can help with WhatsApp messages."
