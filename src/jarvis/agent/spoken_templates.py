from __future__ import annotations

from jarvis.contracts import (
    ErrorCode,
    Outcome,
    ToolResult,
    VerificationResult,
    VerificationStatus,
)

ERROR_TEMPLATES: dict[ErrorCode, str] = {
    ErrorCode.INVALID_TOOL: "I tried to use an unavailable tool and stopped.",
    ErrorCode.INVALID_ARGS: "I could not prepare the request parameters properly.",
    ErrorCode.POLICY_DENIED: "That action is blocked by safety policy.",
    ErrorCode.APPROVAL_DENIED: "Cancelled. Nothing was sent.",
    ErrorCode.APPROVAL_TIMEOUT: "Timed out waiting for approval. Nothing was sent.",
    ErrorCode.CANCELLED: "Stopped. Nothing was sent.",
    ErrorCode.ADAPTER_UNAVAILABLE: "The browser automation tool is not available.",
    ErrorCode.BROWSER_NOT_CONNECTED: "Could not connect to the Jarvis browser.",
    ErrorCode.NOT_LOGGED_IN: "WhatsApp is not logged in. Please scan the QR code in the Jarvis browser.",
    ErrorCode.DOMAIN_NOT_ALLOWED: "That website is not on the allowed list.",
    ErrorCode.ELEMENT_NOT_FOUND: "I could not find the expected control on the page.",
    ErrorCode.AMBIGUOUS_TARGET: "Multiple matching elements were found on the page.",
    ErrorCode.STALE_REF: "The page changed while I was acting. Please try again.",
    ErrorCode.ACTION_BLOCKED: "The target button or input is blocked or disabled.",
    ErrorCode.TIMEOUT: "The operation timed out.",
    ErrorCode.DUPLICATE_ACTION: "I already sent that message a few minutes ago. Should I send it again?",
    ErrorCode.PENDING_ACTION_EXPIRED: "That draft expired before approval. Please ask again.",
    ErrorCode.CONTENT_MISMATCH: (
        "Safety check failed because the chat or text did not match. Nothing was sent."
    ),
    ErrorCode.VERIFICATION_FAILED: "Something different from what you approved appears. Please check.",
    ErrorCode.VERIFICATION_INCONCLUSIVE: "I could not confirm whether it was sent. Please check WhatsApp.",
    ErrorCode.PROVIDER_ERROR: "The language model provider returned an error.",
    ErrorCode.INTERNAL: "An internal error occurred.",
}

DID_NOT_CATCH = "I didn't catch that."


class SpokenTemplates:
    """Deterministic spoken outcome templates (never LLM-generated for failures)."""

    @staticmethod
    def for_error(code: ErrorCode, *, commit_possible: bool = False) -> str:
        if code == ErrorCode.CANCELLED and commit_possible:
            return "Stopped, but the message may already have been sent. Please check."
        return ERROR_TEMPLATES[code]

    @staticmethod
    def for_verification(v: VerificationResult, recipient: str = "") -> str:
        target = f" to {recipient}" if recipient else ""
        if v.status == VerificationStatus.VERIFIED_PRESENT:
            return f"Done. The message{target} appears in the conversation."
        if v.status == VerificationStatus.OBSERVED_SENT:
            return f"Done. The message{target} appears in the conversation and is marked sent."
        if v.status == VerificationStatus.OBSERVED_DELIVERED:
            return f"Done. The message{target} is marked delivered."
        if v.status == VerificationStatus.OBSERVED_READ:
            return f"Done. The message{target} is marked read."
        if v.status == VerificationStatus.OBSERVED_PENDING:
            return f"The message{target} is queued; WhatsApp has not marked it sent yet."
        if v.status == VerificationStatus.NOT_OBSERVED:
            return "I could not confirm it. Please check WhatsApp."
        if v.status == VerificationStatus.MISMATCH:
            return "Something different from what you approved appears. Please check."
        return "I'm not sure. Please check manually."

    @staticmethod
    def for_tool_result(result: ToolResult) -> str:
        if result.verification is not None:
            return SpokenTemplates.for_verification(result.verification)
        if result.error is not None:
            commit_possible = bool(result.error.details.get("commit_possible", False))
            return SpokenTemplates.for_error(result.error.code, commit_possible=commit_possible)
        if result.outcome == Outcome.VERIFIED:
            return "Done."
        if result.outcome == Outcome.CANCELLED:
            return ERROR_TEMPLATES[ErrorCode.CANCELLED]
        if result.outcome == Outcome.DENIED:
            return ERROR_TEMPLATES[ErrorCode.APPROVAL_DENIED]
        if result.outcome == Outcome.INCONCLUSIVE:
            return ERROR_TEMPLATES[ErrorCode.VERIFICATION_INCONCLUSIVE]
        return ERROR_TEMPLATES[ErrorCode.INTERNAL]
