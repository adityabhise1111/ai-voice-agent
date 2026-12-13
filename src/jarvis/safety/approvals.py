from __future__ import annotations

import re
import string
from datetime import UTC, datetime, timedelta
from typing import Literal

from jarvis.config import JarvisConfig
from jarvis.contracts import (
    ApprovalDecision,
    ApprovalManager,
    ApprovalRequest,
    CancellationToken,
    ErrorCode,
    JarvisError,
    OwnerChannel,
    PendingAction,
    ToolSpec,
    new_id,
)

MatchClass = Literal["APPROVED", "DENIED", "EDIT_REQUESTED", "UNCLEAR"]

_AFFIRMATIVE = frozenset(
    {
        "yes",
        "yeah",
        "yep",
        "ok",
        "okay",
        "sure",
        "send",
        "send it",
        "send please",
        "please send",
        "confirm",
        "approve",
        "approved",
        "i approve",
        "aprove",
        "i aprove",
        "go ahead",
        "do it",
        "ok send",
        "ok send it",
        "okay send",
        "okay send it",
        "yes send",
        "yes send it",
        "yes please",
        "yes approve",
        "yes i approve",
        "yes aprove",
        "yes i aprove",
    }
)

_NEGATIVE = frozenset(
    {
        "no",
        "nope",
        "cancel",
        "stop",
        "dont",
        "do not",
        "never mind",
        "abort",
    }
)

_EDIT = frozenset(
    {
        "change",
        "edit",
        "rewrite",
    }
)

_PUNCT_TABLE = str.maketrans("", "", string.punctuation)


class ApprovalMatcher:
    """Deterministic whole-utterance phrase matcher for owner approvals (INTERFACES §7)."""

    @staticmethod
    def normalize(text: str) -> str:
        lowered = text.lower().translate(_PUNCT_TABLE)
        return re.sub(r"\s+", " ", lowered).strip()

    @classmethod
    def match(cls, text: str) -> MatchClass:
        norm = cls.normalize(text)
        if norm in _AFFIRMATIVE:
            return "APPROVED"
        if norm in _NEGATIVE:
            return "DENIED"
        if norm in _EDIT:
            return "EDIT_REQUESTED"
        return "UNCLEAR"


def build_approval_request(
    pending: PendingAction,
    spec: ToolSpec,
    config: JarvisConfig,
    *,
    now: datetime | None = None,
) -> ApprovalRequest:
    """Build an ApprovalRequest from a PendingAction and ToolSpec (CR-15)."""
    ts = now or datetime.now(UTC)
    expires_at = ts + timedelta(seconds=config.safety.approval_timeout_seconds)
    recipient_detail = pending.skill_state.get("recipient_detail")
    if recipient_detail is not None:
        recipient_detail = str(recipient_detail)

    spoken_prompt = (
        f'Send WhatsApp message to {pending.recipient_display}: "{pending.content}". Shall I send it?'
    )
    return ApprovalRequest(
        approval_id=new_id(),
        task_id=pending.task_id,
        tool_name=spec.name,
        risk=spec.risk,
        title="Send WhatsApp message",
        recipient_display=pending.recipient_display,
        recipient_detail=recipient_detail,
        exact_content=pending.content,
        content_sha256=pending.content_sha256,
        spoken_prompt=spoken_prompt,
        expires_at=expires_at,
    )


class RuntimeApprovalManager(ApprovalManager):
    """Requests single-use owner approval over OwnerChannel with deterministic matching."""

    def __init__(self, *, max_reprompts: int = 1, listen_seconds: float = 6.0) -> None:
        self._max_reprompts = max_reprompts
        self._listen_seconds = listen_seconds
        self._used_ids: set[str] = set()

    async def request(
        self, req: ApprovalRequest, owner: OwnerChannel, token: CancellationToken
    ) -> ApprovalDecision:
        if req.approval_id in self._used_ids:
            raise JarvisError(
                ErrorCode.DUPLICATE_ACTION,
                f"Approval {req.approval_id} already consumed",
            )
        self._used_ids.add(req.approval_id)

        try:
            token.raise_if_cancelled()
            await owner.say(req.spoken_prompt, token=token)
        except JarvisError as exc:
            if exc.code == ErrorCode.CANCELLED:
                return ApprovalDecision(
                    approval_id=req.approval_id,
                    status="CANCELLED",
                    via="voice",
                    raw_reply=None,
                    decided_at=datetime.now(UTC),
                    content_sha256=req.content_sha256,
                )
            raise

        reprompts_left = self._max_reprompts
        while True:
            remaining = (req.expires_at - datetime.now(UTC)).total_seconds()
            if remaining <= 0:
                return ApprovalDecision(
                    approval_id=req.approval_id,
                    status="TIMEOUT",
                    via="voice",
                    raw_reply=None,
                    decided_at=datetime.now(UTC),
                    content_sha256=req.content_sha256,
                )
            try:
                reply = await owner.listen_short(
                    max_seconds=min(self._listen_seconds, remaining),
                    token=token,
                )
            except JarvisError as exc:
                status: Literal["CANCELLED", "TIMEOUT"] = (
                    "CANCELLED" if exc.code == ErrorCode.CANCELLED else "TIMEOUT"
                )
                return ApprovalDecision(
                    approval_id=req.approval_id,
                    status=status,
                    via="voice",
                    raw_reply=None,
                    decided_at=datetime.now(UTC),
                    content_sha256=req.content_sha256,
                )

            matched = ApprovalMatcher.match(reply.text)
            if matched != "UNCLEAR":
                return ApprovalDecision(
                    approval_id=req.approval_id,
                    status=matched,
                    via=reply.via,
                    raw_reply=reply.text,
                    decided_at=datetime.now(UTC),
                    content_sha256=req.content_sha256,
                )

            if reprompts_left <= 0:
                return ApprovalDecision(
                    approval_id=req.approval_id,
                    status="DENIED",
                    via=reply.via,
                    raw_reply=reply.text,
                    decided_at=datetime.now(UTC),
                    content_sha256=req.content_sha256,
                )

            reprompts_left -= 1
            try:
                await owner.say("Please say yes to send, no to cancel, or change to edit.", token=token)
            except JarvisError as exc:
                if exc.code == ErrorCode.CANCELLED:
                    return ApprovalDecision(
                        approval_id=req.approval_id,
                        status="CANCELLED",
                        via=reply.via,
                        raw_reply=reply.text,
                        decided_at=datetime.now(UTC),
                        content_sha256=req.content_sha256,
                    )
                raise
