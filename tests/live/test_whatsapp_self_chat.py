from __future__ import annotations

import os
from pathlib import Path

import pytest
from tests.fakes import FakeOwnerChannel, InMemoryCancellationToken

from jarvis.adapters.browser import AgentBrowserCliAdapter, ChromeBrowserLauncher
from jarvis.config import load_config
from jarvis.contracts import (
    Adapters,
    ExecutionContext,
    OwnerReply,
)
from jarvis.safety import JsonlActionLedger, RuntimePendingActionStore
from jarvis.skills.whatsapp import WhatsAppSkill


@pytest.mark.whatsapp_live
async def test_whatsapp_live_self_chat_prepare_only(tmp_path: Path) -> None:
    cfg = load_config(Path("config/config.example.toml"), Path(".env"))
    self_chat = os.environ.get("JARVIS_SELF_CHAT_NAME", "").strip()
    if not self_chat:
        pytest.skip("JARVIS_SELF_CHAT_NAME not set; self-chat guard active (D-15)")

    launcher = ChromeBrowserLauncher(host=cfg.browser.cdp_host, session=cfg.browser.session_name)
    adapter = AgentBrowserCliAdapter(
        allowed_domains=cfg.browser.allowed_domains,
        session=cfg.browser.session_name,
    )
    skill = WhatsAppSkill(launcher=launcher)
    tok = InMemoryCancellationToken()
    ctx = ExecutionContext(
        task_id="live_prep",
        tool_call_id="c1",
        cancel=tok,
        adapters=Adapters(browser=adapter),
        owner=FakeOwnerChannel(replies=[OwnerReply(text="no", via="console")]),
        ledger=JsonlActionLedger(tmp_path / "ledger.jsonl"),
        pending=RuntimePendingActionStore(),
        config=cfg,
    )
    out = await skill.prepare(
        contact_query=self_chat,
        message="Jarvis self-chat prepare test.",
        ctx=ctx,
    )
    assert out.data["status"] == "PREPARED"
    await adapter.disconnect()
