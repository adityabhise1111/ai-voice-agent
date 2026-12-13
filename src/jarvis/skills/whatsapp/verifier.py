from __future__ import annotations

import asyncio
import hashlib
import re
import time
from typing import Any

from jarvis.contracts import (
    Evidence,
    ExecutionContext,
    Outcome,
    PendingAction,
    VerificationResult,
    VerificationStatus,
    Verifier,
    normalize_for_compare,
)
from jarvis.skills.whatsapp.anchors import MESSAGE_LIST_SCOPE


def extract_outgoing_messages(snapshot_text: str) -> list[str]:
    """Extract outgoing message lines from a scoped message-list snapshot."""
    lines = [ln.strip() for ln in snapshot_text.splitlines() if ln.strip()]
    out: list[str] = []
    _time_re = re.compile(r"^\d{1,2}:\d{2}\s*(?:AM|PM)?$", re.IGNORECASE)
    _skip_prefixes = (
        "- button",
        "- textbox",
        "- heading",
        "- banner",
        "- generic",
        "- image",
        "- row",
        "- contentinfo",
        "- paragraph",
        "- LineBreak",
    )
    for ln in lines:
        if ln.startswith("- StaticText "):
            m = re.match(r'^-\s+StaticText\s+"(.*)"$', ln)
            if m:
                val = m.group(1).strip()
                if val and not _time_re.match(val):
                    out.append(val)
            continue
        if ln.startswith(_skip_prefixes):
            continue
        if ln.startswith("- ") or ln.startswith("outgoing:") or "data-outgoing" in ln:
            cleaned = ln.removeprefix("- ").removeprefix("outgoing:").strip()
            if cleaned and not _time_re.match(cleaned):
                out.append(cleaned)
    return out


def fingerprint_messages(messages: list[str]) -> dict[str, Any]:
    tail = messages[-5:]
    hashes = [hashlib.sha256(normalize_for_compare(m).encode()).hexdigest() for m in tail]
    return {"count": len(messages), "tail_hashes": hashes}


class WhatsAppMessagePresentVerifier(Verifier):
    """Independent post-send verifier for WhatsApp Web (ARCH §12, INTERFACES §11)."""

    name = "whatsapp_message_present"

    def __init__(self, *, wait_s: float = 0.5) -> None:
        self._wait_s = wait_s

    async def verify(
        self, pending: PendingAction, pre: dict[str, Any], ctx: ExecutionContext
    ) -> VerificationResult:
        t0 = time.perf_counter()
        browser = ctx.adapters.browser
        if browser is None:
            return VerificationResult(
                status=VerificationStatus.INCONCLUSIVE,
                outcome=Outcome.INCONCLUSIVE,
                expected_sha256=pending.content_sha256,
                waited_s=0.0,
                notes="Browser adapter missing during verification",
                spoken_claim_level="none",
            )

        pre_fp = pre.get("pre_send_fingerprint") or {"count": 0, "tail_hashes": []}
        pre_count = int(pre_fp.get("count", 0))
        pre_hashes: list[str] = list(pre_fp.get("tail_hashes") or [])
        expected_norm = normalize_for_compare(pending.content)
        expected_msg_hash = hashlib.sha256(expected_norm.encode()).hexdigest()

        for attempt in range(2):
            if ctx.cancel.cancelled:
                return VerificationResult(
                    status=VerificationStatus.INCONCLUSIVE,
                    outcome=Outcome.INCONCLUSIVE,
                    expected_sha256=pending.content_sha256,
                    waited_s=round(time.perf_counter() - t0, 3),
                    notes="Cancelled during verification wait",
                    spoken_claim_level="none",
                )
            if attempt > 0 and self._wait_s > 0:
                await asyncio.sleep(self._wait_s)

            snap = await browser.snapshot(interactive=False, compact=True, scope=MESSAGE_LIST_SCOPE)
            msgs = extract_outgoing_messages(snap.text)
            if not msgs:
                continue

            newest = msgs[-1]
            newest_norm = normalize_for_compare(newest)
            newest_hash = hashlib.sha256(newest_norm.encode()).hexdigest()

            is_newer = len(msgs) > pre_count or (len(pre_hashes) == 0 or newest_hash != pre_hashes[-1])
            if not is_newer:
                continue

            if newest_norm == expected_norm:
                return VerificationResult(
                    status=VerificationStatus.VERIFIED_PRESENT,
                    outcome=Outcome.VERIFIED,
                    expected_sha256=pending.content_sha256,
                    observed_sha256=newest_hash,
                    evidence=[
                        Evidence(
                            kind="hash",
                            summary="Newest outgoing message matches approved text",
                            sha256=expected_msg_hash,
                        )
                    ],
                    waited_s=round(time.perf_counter() - t0, 3),
                    spoken_claim_level="present",
                )

            return VerificationResult(
                status=VerificationStatus.MISMATCH,
                outcome=Outcome.FAILED,
                expected_sha256=pending.content_sha256,
                observed_sha256=newest_hash,
                evidence=[
                    Evidence(
                        kind="hash",
                        summary="Newest outgoing message differs from approved text",
                        sha256=newest_hash,
                    )
                ],
                waited_s=round(time.perf_counter() - t0, 3),
                spoken_claim_level="none",
            )

        return VerificationResult(
            status=VerificationStatus.NOT_OBSERVED,
            outcome=Outcome.INCONCLUSIVE,
            expected_sha256=pending.content_sha256,
            waited_s=round(time.perf_counter() - t0, 3),
            notes="Message not observed in newest outgoing messages",
            spoken_claim_level="none",
        )
