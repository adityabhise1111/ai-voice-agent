from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from jarvis.contracts import (
    BrowserLauncher,
    BrowserTarget,
    ErrorCode,
    Evidence,
    ExecutionContext,
    JarvisError,
    Locator,
    PendingAction,
    ToolOutput,
    compute_content_sha256,
    new_id,
    normalize_for_compare,
)
from jarvis.skills.whatsapp.anchors import (
    CHAT_HEADER,
    COMPOSER,
    MESSAGE_LIST_SCOPE,
    QR_INDICATOR,
    SEARCH_BOX,
    SEND_BUTTON,
)
from jarvis.skills.whatsapp.matching import ContactCandidate, normalize_name, rank_candidates
from jarvis.skills.whatsapp.verifier import extract_outgoing_messages, fingerprint_messages


class WhatsAppSkill:
    """Two-phase WhatsApp Web skill: prepare (no typing) -> approved commit -> verify."""

    def __init__(self, *, launcher: BrowserLauncher | None = None) -> None:
        self._launcher = launcher
        self._candidates_by_task: dict[str, list[ContactCandidate]] = {}

    async def _ensure_browser(self, ctx: ExecutionContext) -> Any:
        browser = ctx.adapters.browser
        if browser is None:
            raise JarvisError(ErrorCode.ADAPTER_UNAVAILABLE, "BrowserAdapter not configured")
        if not await browser.is_connected():
            if self._launcher is not None:
                target = await self._launcher.ensure_running(
                    binary=ctx.config.browser.browser_binary or None,
                    profile_dir=ctx.config.browser.profile_dir,
                    port=ctx.config.browser.cdp_port,
                    token=ctx.cancel,
                )
            else:
                target = BrowserTarget(
                    cdp_host=ctx.config.browser.cdp_host,
                    cdp_port=ctx.config.browser.cdp_port,
                    session=ctx.config.browser.session_name,
                )
            await browser.connect(target, token=ctx.cancel)
        return browser

    async def prepare(
        self,
        *,
        contact_query: str,
        message: str,
        contact_choice: str | None = None,
        ctx: ExecutionContext,
    ) -> ToolOutput:
        browser = await self._ensure_browser(ctx)
        await browser.open_url(ctx.config.whatsapp.url)
        snap = await browser.snapshot()

        if await browser.resolve(QR_INDICATOR, snap):
            raise JarvisError(
                ErrorCode.NOT_LOGGED_IN,
                "WhatsApp Web is showing the QR login screen.",
            )

        chosen: ContactCandidate | None = None
        if contact_choice is not None:
            stored = self._candidates_by_task.get(ctx.task_id, [])
            chosen = next((c for c in stored if c.id == contact_choice), None)
            if chosen is None:
                raise JarvisError(
                    ErrorCode.INVALID_ARGS,
                    f"Unknown contact_choice: {contact_choice!r}",
                )
        else:
            await browser.fill(SEARCH_BOX, contact_query)
            res_snap = await browser.snapshot()
            raw_cands: list[ContactCandidate] = []
            idx = 1
            for ref_info in res_snap.refs.values():
                if ref_info.role in {"button", "listitem", "row", "option"} and ref_info.name:
                    if ref_info.name == "Send":
                        continue
                    raw_cands.append(
                        ContactCandidate(
                            id=f"c{idx}",
                            display=ref_info.name,
                            detail=ref_info.value or "",
                            is_group=("group" in (ref_info.value or "").lower()),
                        )
                    )
                    idx += 1

            decision, ranked = rank_candidates(
                contact_query,
                raw_cands,
                min_match_score=ctx.config.whatsapp.min_match_score,
                ambiguity_margin=ctx.config.whatsapp.ambiguity_margin,
                allow_group_chats=ctx.config.whatsapp.allow_group_chats,
            )
            if decision == "NOT_FOUND":
                return ToolOutput(
                    data={"status": "NOT_FOUND", "query": contact_query},
                    evidence=[Evidence(kind="text", summary=f"No contact matched {contact_query}")],
                )
            if decision == "AMBIGUOUS":
                self._candidates_by_task[ctx.task_id] = ranked
                names_str = ", ".join(c.display for c in ranked[:4])
                return ToolOutput(
                    data={
                        "status": "AMBIGUOUS",
                        "candidates": [
                            {"id": c.id, "display": c.display, "detail": c.detail} for c in ranked[:5]
                        ],
                        "question_for_owner": f"I found multiple contacts: {names_str}. Which one?",
                    },
                    evidence=[Evidence(kind="count", summary=f"{len(ranked)} matching contacts")],
                )
            chosen = ranked[0]

        await browser.click(Locator(name=chosen.display))
        header_text = (await browser.get_text(CHAT_HEADER)).strip()
        if normalize_name(header_text) != normalize_name(chosen.display):
            raise JarvisError(
                ErrorCode.CONTENT_MISMATCH,
                f"Opened chat header {header_text!r} does not match {chosen.display!r}",
            )

        composer_text = (await browser.get_text(COMPOSER)).strip()
        if composer_text:
            raise JarvisError(
                ErrorCode.CONTENT_MISMATCH,
                "Composer already contains leftover draft text.",
            )

        recipient_id = normalize_name(header_text)
        pa_id = f"pa_{new_id()[:12]}"
        now = datetime.now(UTC)
        expires_at = now + timedelta(seconds=ctx.config.safety.pending_action_ttl_seconds)
        sha = compute_content_sha256(recipient_id, message)

        pending = PendingAction(
            pending_action_id=pa_id,
            task_id=ctx.task_id,
            kind="whatsapp_message",
            recipient_id=recipient_id,
            recipient_display=header_text,
            content=message,
            content_sha256=sha,
            created_at=now,
            expires_at=expires_at,
            state="PREPARED",
            skill_state={
                "chat_header_text": header_text,
                "recipient_detail": chosen.detail or "individual chat",
            },
        )
        ctx.pending.put(pending)
        return ToolOutput(
            data={
                "status": "PREPARED",
                "pending_action_id": pa_id,
                "recipient_display": header_text,
                "recipient_detail": chosen.detail or "individual chat",
                "message": message,
                "expires_in_s": int(ctx.config.safety.pending_action_ttl_seconds),
            },
            evidence=[Evidence(kind="text", summary=f"Prepared chat with {header_text}")],
            pending_action_id=pa_id,
            committed=False,
        )

    async def commit(self, *, pending_action_id: str, ctx: ExecutionContext) -> ToolOutput:
        pending = ctx.pending.get(pending_action_id)
        if pending is None or pending.state != "APPROVED":
            raise JarvisError(
                ErrorCode.PENDING_ACTION_EXPIRED,
                "Pending action is not in APPROVED state",
            )
        if datetime.now(UTC) >= pending.expires_at:
            ctx.pending.expire_due(datetime.now(UTC))
            raise JarvisError(ErrorCode.PENDING_ACTION_EXPIRED, "Pending action expired")

        ctx.pending.transition(pending_action_id, "COMMITTING")
        browser = await self._ensure_browser(ctx)

        # Pre-send checks (SECURITY §13)
        expected_header = str(pending.skill_state.get("chat_header_text", ""))
        actual_header = (await browser.get_text(CHAT_HEADER)).strip()
        if normalize_name(actual_header) != normalize_name(expected_header):
            raise JarvisError(
                ErrorCode.CONTENT_MISMATCH,
                "Chat header changed before send",
                details={"commit_possible": False},
            )

        existing_composer = (await browser.get_text(COMPOSER)).strip()
        if existing_composer:
            raise JarvisError(
                ErrorCode.CONTENT_MISMATCH,
                "Composer is not empty before typing",
                details={"commit_possible": False},
            )

        await browser.fill(COMPOSER, pending.content)
        readback = await browser.get_text(COMPOSER)
        if normalize_for_compare(readback) != normalize_for_compare(pending.content):
            raise JarvisError(
                ErrorCode.CONTENT_MISMATCH,
                "Composer read-back did not match approved text",
                details={"commit_possible": False},
            )

        # Capture pre-send fingerprint before issuing the single send action
        pre_snap = await browser.snapshot(interactive=False, compact=True, scope=MESSAGE_LIST_SCOPE)
        pre_msgs = extract_outgoing_messages(pre_snap.text)
        pre_fp = fingerprint_messages(pre_msgs)
        pending.skill_state["pre_send_fingerprint"] = pre_fp

        # Point of no return: any exception after composer equality check sets commit_possible=True
        try:
            await browser.click(SEND_BUTTON)
        except JarvisError as exc:
            details = dict(exc.details)
            details["commit_possible"] = True
            raise JarvisError(exc.code, exc.message, retryable=False, details=details) from exc
        except Exception as exc:
            raise JarvisError(
                ErrorCode.INTERNAL,
                f"Send action failed: {exc}",
                retryable=False,
                details={"commit_possible": True},
            ) from exc

        ctx.pending.transition(pending_action_id, "COMMITTED")
        return ToolOutput(
            data={"sent": True, "recipient": pending.recipient_display},
            evidence=[Evidence(kind="hash", summary="Send issued", sha256=pending.content_sha256)],
            pending_action_id=pending_action_id,
            committed=True,
        )

    async def cancel(self, *, pending_action_id: str, ctx: ExecutionContext) -> ToolOutput:
        pending = ctx.pending.get(pending_action_id)
        if pending is not None and pending.state in {"PREPARED", "APPROVED"}:
            ctx.pending.transition(pending_action_id, "CANCELLED")
        return ToolOutput(
            data={"status": "CANCELLED", "pending_action_id": pending_action_id},
            evidence=[Evidence(kind="text", summary="Prepared message cancelled")],
            committed=False,
        )
