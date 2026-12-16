from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from tests.fakes import (
    FakeBrowserAdapter,
    FakeBrowserState,
    FakeOwnerChannel,
    InMemoryCancellationToken,
    InMemoryLedger,
)

from jarvis.config import JarvisConfig
from jarvis.contracts import (
    Adapters,
    BrowserTarget,
    ErrorCode,
    ExecutionContext,
    JarvisError,
    PendingAction,
    RefInfo,
    compute_content_sha256,
)
from jarvis.safety import RuntimePendingActionStore
from jarvis.skills.whatsapp import WhatsAppSkill


def _ectx(browser: FakeBrowserAdapter, pending: RuntimePendingActionStore) -> ExecutionContext:
    return ExecutionContext(
        task_id="t1",
        tool_call_id="c1",
        cancel=InMemoryCancellationToken(),
        adapters=Adapters(browser=browser),
        owner=FakeOwnerChannel(),
        ledger=InMemoryLedger(),
        pending=pending,
        config=JarvisConfig(),
    )


@pytest.mark.unit
async def test_commit_pre_send_checks_header_mismatch_and_leftover_draft() -> None:
    now = datetime.now(UTC)
    pending = RuntimePendingActionStore()
    pa = PendingAction(
        pending_action_id="pa_1",
        task_id="t1",
        kind="whatsapp_message",
        recipient_id="aditya bhise",
        recipient_display="Aditya Bhise",
        content="Hello",
        content_sha256=compute_content_sha256("aditya bhise", "Hello"),
        created_at=now,
        expires_at=now + timedelta(seconds=120),
        state="PREPARED",
        skill_state={"chat_header_text": "Aditya Bhise"},
    )
    pending.put(pa)
    pending.transition("pa_1", "APPROVED")

    # 1. Header mismatch
    browser_bad_hdr = FakeBrowserAdapter(
        states={
            "default": FakeBrowserState(
                url="https://web.whatsapp.com/",
                snapshot_text="",
                refs={
                    "e1": RefInfo(ref="e1", role="heading", name="Wrong Person", value="Wrong Person"),
                    "e2": RefInfo(ref="e2", role="textbox", name="Type a message", value=""),
                },
            )
        }
    )
    await browser_bad_hdr.connect(
        target=__import__("jarvis.contracts", fromlist=["BrowserTarget"]).BrowserTarget(cdp_port=9333),
        token=InMemoryCancellationToken(),
    )
    skill = WhatsAppSkill()
    with pytest.raises(JarvisError) as exc_info:
        await skill.commit(pending_action_id="pa_1", ctx=_ectx(browser_bad_hdr, pending))
    assert exc_info.value.code == ErrorCode.CONTENT_MISMATCH
    assert exc_info.value.details.get("commit_possible") is False

    # 2. Leftover draft in composer
    pa2 = pa.model_copy(update={"pending_action_id": "pa_2"})
    pending.put(pa2)
    pending.transition("pa_2", "APPROVED")
    browser_draft = FakeBrowserAdapter(
        states={
            "default": FakeBrowserState(
                url="https://web.whatsapp.com/",
                snapshot_text="",
                refs={
                    "e1": RefInfo(ref="e1", role="heading", name="Aditya Bhise", value="Aditya Bhise"),
                    "e2": RefInfo(ref="e2", role="textbox", name="Type a message", value="old draft"),
                },
            )
        }
    )
    await browser_draft.connect(
        target=__import__("jarvis.contracts", fromlist=["BrowserTarget"]).BrowserTarget(cdp_port=9333),
        token=InMemoryCancellationToken(),
    )
    with pytest.raises(JarvisError) as exc_info2:
        await skill.commit(pending_action_id="pa_2", ctx=_ectx(browser_draft, pending))
    assert exc_info2.value.code == ErrorCode.CONTENT_MISMATCH
    assert exc_info2.value.details.get("commit_possible") is False


@pytest.mark.unit
async def test_prepare_finds_contact_after_messages_search_section() -> None:
    browser = FakeBrowserAdapter(
        states={
            "idle": FakeBrowserState(
                url="https://web.whatsapp.com/",
                snapshot_text='- textbox "Search" [ref=e1]',
                refs={"e1": RefInfo(ref="e1", role="textbox", name="Search")},
                on={("fill", "Search"): "results"},
            ),
            "results": FakeBrowserState(
                url="https://web.whatsapp.com/",
                snapshot_text=(
                    '- textbox "Search" [ref=e1]\n'
                    '- heading "Messages" [ref=e2]\n'
                    '- gridcell "Sumitra 1:19 PM https://example.com" [ref=e10]\n'
                    '- heading "Contacts" [ref=e3]\n'
                    '- button "Sumitra" [ref=e4]'
                ),
                refs={
                    "e10": RefInfo(
                        ref="e10",
                        role="gridcell",
                        name="Sumitra 1:19 PM https://example.com",
                    ),
                    "e2": RefInfo(ref="e2", role="heading", name="Messages"),
                    "e3": RefInfo(ref="e3", role="heading", name="Contacts"),
                    "e4": RefInfo(ref="e4", role="button", name="Sumitra"),
                    "e1": RefInfo(ref="e1", role="textbox", name="Search"),
                },
                on={("click", "Sumitra"): "chat_open"},
            ),
            "chat_open": FakeBrowserState(
                url="https://web.whatsapp.com/",
                snapshot_text=(
                    '- button "Contact info Sumitra" [ref=e6]\n'
                    '- textbox "Type a message" [ref=e7]'
                ),
                refs={
                    "e6": RefInfo(ref="e6", role="button", name="Contact info Sumitra"),
                    "e7": RefInfo(ref="e7", role="textbox", name="Type a message", value=""),
                },
            ),
        },
        initial_state="idle",
    )
    pending = RuntimePendingActionStore()
    await browser.connect(
        target=BrowserTarget(cdp_port=9333),
        token=InMemoryCancellationToken(),
    )

    result = await WhatsAppSkill().prepare(
        contact_query="Sumitra",
        message="Hi",
        ctx=_ectx(browser, pending),
    )

    assert result.data["status"] == "PREPARED"
    assert result.data["recipient_display"] == "Sumitra"
    assert ("click", {"role": "button", "name": "Sumitra"}) in browser.actions
