from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from tests.fakes import (
    FakeBrowserAdapter,
    FakeBrowserLauncher,
    FakeBrowserState,
    FakeOwnerChannel,
    InMemoryCancellationToken,
    ScriptedLLMProvider,
)

from jarvis.agent import RuntimeOrchestrator
from jarvis.config import JarvisConfig
from jarvis.contracts import (
    Adapters,
    ErrorCode,
    ExecutionContext,
    LLMResponse,
    Message,
    Outcome,
    OwnerReply,
    RefInfo,
    Role,
    TaskContext,
    ToolCall,
    UserRequest,
    Verifier,
)
from jarvis.observability import AuditWriter
from jarvis.safety import (
    JsonlActionLedger,
    RuntimeApprovalManager,
    RuntimePendingActionStore,
    RuntimePolicyEngine,
)
from jarvis.skills.whatsapp import WhatsAppSkill, register_whatsapp_tools
from jarvis.tools import RuntimeActionExecutor, RuntimeToolRegistry


def _whatsapp_states() -> dict[str, FakeBrowserState]:
    return {
        "idle": FakeBrowserState(
            url="https://web.whatsapp.com/",
            snapshot_text='- textbox "Search input textbox" [ref=e1]',
            refs={
                "e1": RefInfo(ref="e1", role="textbox", name="Search input textbox"),
            },
            on={("fill", "Search input textbox"): "results"},
        ),
        "results": FakeBrowserState(
            url="https://web.whatsapp.com/",
            snapshot_text='- button "Aditya Bhise" [ref=e2]',
            refs={
                "e1": RefInfo(ref="e1", role="textbox", name="Search input textbox"),
                "e2": RefInfo(ref="e2", role="button", name="Aditya Bhise", value="individual chat"),
            },
            on={("click", "Aditya Bhise"): "chat_open"},
        ),
        "chat_open": FakeBrowserState(
            url="https://web.whatsapp.com/",
            snapshot_text='- heading "Aditya Bhise"\n- Earlier message',
            refs={
                "e10": RefInfo(ref="e10", role="heading", name="Aditya Bhise", value="Aditya Bhise"),
                "e11": RefInfo(ref="e11", role="textbox", name="Type a message", value=""),
                "e12": RefInfo(ref="e12", role="button", name="Send"),
            },
            on={("click", "Send"): "chat_sent"},
        ),
        "chat_sent": FakeBrowserState(
            url="https://web.whatsapp.com/",
            snapshot_text=(
                '- heading "Aditya Bhise"\n'
                "- Earlier message\n"
                "- I won't be able to come this morning. Can we have the meeting at 2 PM?"
            ),
            refs={
                "e10": RefInfo(ref="e10", role="heading", name="Aditya Bhise", value="Aditya Bhise"),
                "e11": RefInfo(ref="e11", role="textbox", name="Type a message", value=""),
                "e12": RefInfo(ref="e12", role="button", name="Send"),
            },
        ),
    }


def _resp(content: str | None = None, tool_calls: list[ToolCall] | None = None) -> LLMResponse:
    return LLMResponse(
        message=Message(role=Role.ASSISTANT, content=content, tool_calls=tool_calls or []),
        finish_reason="tool_calls" if tool_calls else "stop",
        model="m",
        provider="scripted",
        latency_s=0.01,
    )


@pytest.mark.integration
async def test_whatsapp_poc_happy_path_and_duplicate_guard(tmp_path: Path) -> None:
    cfg = JarvisConfig()
    browser = FakeBrowserAdapter(states=_whatsapp_states(), initial_state="idle")
    launcher = FakeBrowserLauncher(alive=True)
    skill = WhatsAppSkill(launcher=launcher)
    reg = RuntimeToolRegistry()
    verifiers: dict[str, Verifier] = {}
    register_whatsapp_tools(reg, skill, verifiers)

    audit = AuditWriter(tmp_path / "audit.jsonl", run_id="r_wa")
    ledger = JsonlActionLedger(tmp_path / "ledger.jsonl")
    pending = RuntimePendingActionStore()
    owner = FakeOwnerChannel(replies=[OwnerReply(text="yes", via="voice")])
    exe = RuntimeActionExecutor(
        registry=reg,
        policy=RuntimePolicyEngine.from_file(Path("config/policy.example.toml")),
        approvals=RuntimeApprovalManager(),
        verifiers=verifiers,
        audit=audit,
    )
    tok = InMemoryCancellationToken()

    # Capture pending_action_id dynamically via a small wrapper or predictable id?
    # Note: skill generates pa_<hex>, so in scripted LLM we can't guess pa_<hex> unless we
    # intercept or inspect. Let's have ScriptedLLMProvider or a tiny dynamic provider read the
    # tool result from messages!
    msg_text = "I won't be able to come this morning. Can we have the meeting at 2 PM?"

    class _DynamicScriptedLLM(ScriptedLLMProvider):
        async def chat(self, req: Any, *, token: Any) -> LLMResponse:
            self.requests.append(req)
            last_msg = req.messages[-1]
            if last_msg.role == Role.USER:
                return _resp(
                    tool_calls=[
                        ToolCall(
                            id="tc_prep",
                            name="whatsapp_prepare_message",
                            arguments={"contact_query": "Aditya Bhise", "message": msg_text},
                        )
                    ]
                )
            if last_msg.role == Role.TOOL and last_msg.name == "whatsapp_prepare_message":
                import json

                data = json.loads(last_msg.content or "{}")["data"]
                pa_id = data["pending_action_id"]
                return _resp(
                    tool_calls=[
                        ToolCall(
                            id="tc_send",
                            name="whatsapp_send_prepared",
                            arguments={"pending_action_id": pa_id},
                        )
                    ]
                )
            return _resp(content="Done.")

    orch = RuntimeOrchestrator(
        config=cfg,
        provider=_DynamicScriptedLLM([]),
        registry=reg,
        executor=exe,
        ectx_factory=lambda c: ExecutionContext(
            task_id="t_wa",
            tool_call_id=c.id,
            cancel=tok,
            adapters=Adapters(browser=browser),
            owner=owner,
            ledger=ledger,
            pending=pending,
            config=cfg,
        ),
    )

    now = datetime.now(UTC)
    req = UserRequest(
        task_id="t_wa",
        text=f"Message Aditya Bhise: {msg_text}",
        source="voice",
        received_at=now,
    )
    res = await orch.handle(
        req,
        TaskContext(
            task_id="t_wa", request=req, started_at=now, deadline=now + timedelta(seconds=60), cancel=tok
        ),
        owner,
    )
    assert res.outcome == Outcome.VERIFIED
    assert "appears in the conversation" in res.spoken_summary
    assert any("Aditya Bhise" in s and msg_text in s for s in owner.said)

    # Verify prepare did NOT type before commit (first fill was Search, second fill was composer)
    fills = [a for a in browser.actions if a[0] == "fill"]
    assert fills[0][1]["name"] == "Search input textbox"
    assert fills[1][1]["name"] == "Type a message"

    # Re-run identical request within duplicate window -> DUPLICATE_ACTION
    browser2 = FakeBrowserAdapter(states=_whatsapp_states(), initial_state="idle")
    owner2 = FakeOwnerChannel(replies=[OwnerReply(text="yes", via="voice")])
    orch2 = RuntimeOrchestrator(
        config=cfg,
        provider=_DynamicScriptedLLM([]),
        registry=reg,
        executor=exe,
        ectx_factory=lambda c: ExecutionContext(
            task_id="t_wa2",
            tool_call_id=c.id,
            cancel=tok,
            adapters=Adapters(browser=browser2),
            owner=owner2,
            ledger=ledger,
            pending=pending,
            config=cfg,
        ),
    )
    res2 = await orch2.handle(
        req.model_copy(update={"task_id": "t_wa2"}),
        TaskContext(
            task_id="t_wa2",
            request=req,
            started_at=now,
            deadline=now + timedelta(seconds=60),
            cancel=tok,
        ),
        owner2,
    )
    assert res2.outcome == Outcome.DENIED
    assert "already sent" in res2.spoken_summary.lower()


@pytest.mark.integration
async def test_whatsapp_qr_not_logged_in() -> None:
    cfg = JarvisConfig()
    qr_state = FakeBrowserState(
        url="https://web.whatsapp.com/",
        snapshot_text='- button "Link with phone number instead." [ref=e1]',
        refs={"e1": RefInfo(ref="e1", role="button", name="Link with phone number instead.")},
    )
    browser = FakeBrowserAdapter(states={"qr": qr_state}, initial_state="qr")
    skill = WhatsAppSkill()
    reg = RuntimeToolRegistry()
    verifiers: dict[str, Verifier] = {}
    register_whatsapp_tools(reg, skill, verifiers)
    exe = RuntimeActionExecutor(
        registry=reg,
        policy=RuntimePolicyEngine.from_file(Path("config/policy.example.toml")),
        approvals=RuntimeApprovalManager(),
        verifiers=verifiers,
    )
    tok = InMemoryCancellationToken()
    owner = FakeOwnerChannel()
    orch = RuntimeOrchestrator(
        config=cfg,
        provider=ScriptedLLMProvider(
            [
                _resp(
                    tool_calls=[
                        ToolCall(
                            id="1",
                            name="whatsapp_prepare_message",
                            arguments={"contact_query": "Aditya", "message": "Hi"},
                        )
                    ]
                )
            ]
        ),
        registry=reg,
        executor=exe,
        ectx_factory=lambda c: ExecutionContext(
            task_id="t_qr",
            tool_call_id=c.id,
            cancel=tok,
            adapters=Adapters(browser=browser),
            owner=owner,
            ledger=JsonlActionLedger(Path("state/test_qr_ledger.jsonl")),
            pending=RuntimePendingActionStore(),
            config=cfg,
        ),
    )
    now = datetime.now(UTC)
    req = UserRequest(task_id="t_qr", text="Message Aditya hi", source="console", received_at=now)
    res = await orch.handle(
        req,
        TaskContext(
            task_id="t_qr", request=req, started_at=now, deadline=now + timedelta(seconds=60), cancel=tok
        ),
        owner,
    )
    assert res.outcome == Outcome.FAILED
    assert "QR code" in res.spoken_summary
    assert res.tool_results[0].error and res.tool_results[0].error.code == ErrorCode.NOT_LOGGED_IN
