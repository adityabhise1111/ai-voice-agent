from __future__ import annotations

from typing import Any

from jarvis.contracts import (
    ExecutionContext,
    RiskLevel,
    SideEffect,
    ToolOutput,
    ToolRegistry,
    ToolSpec,
    Verifier,
)
from jarvis.skills.whatsapp.skill import WhatsAppSkill
from jarvis.skills.whatsapp.verifier import WhatsAppMessagePresentVerifier


def register_whatsapp_tools(
    registry: ToolRegistry,
    skill: WhatsAppSkill,
    verifiers: dict[str, Verifier],
) -> None:
    """Register WhatsApp prepare, send, cancel tools and verifier (INTERFACES §12)."""
    verifiers[WhatsAppMessagePresentVerifier.name] = WhatsAppMessagePresentVerifier()

    prepare_spec = ToolSpec(
        name="whatsapp_prepare_message",
        description=(
            "Find a WhatsApp contact by name and prepare (but NOT send) a message to them. "
            "Opens the conversation and returns the draft for owner approval. "
            "If several contacts match, returns candidates instead; then call again with "
            "contact_choice. Never sends anything."
        ),
        parameters={
            "type": "object",
            "properties": {
                "contact_query": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 80,
                    "description": "Name as spoken by the owner, e.g. 'Aditya Bhise'.",
                },
                "message": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 1000,
                    "description": (
                        "Final message text in the owner's voice, first person, "
                        "faithful to the request; no invented facts."
                    ),
                },
                "contact_choice": {
                    "type": "string",
                    "description": "Candidate id from an earlier ambiguous result. Omit on first call.",
                },
            },
            "required": ["contact_query", "message"],
            "additionalProperties": False,
        },
        risk=RiskLevel.L1_INTERACT,
        side_effect=SideEffect.LOCAL_UI,
        tier="skill",
        exposed_to_llm=True,
        idempotent=True,
        domains=["web.whatsapp.com"],
    )

    send_spec = ToolSpec(
        name="whatsapp_send_prepared",
        description=(
            "Send the message prepared by whatsapp_prepare_message, after the owner approves. "
            "The owner is asked automatically; do not ask the owner yourself. "
            "Sends exactly the prepared text."
        ),
        parameters={
            "type": "object",
            "properties": {"pending_action_id": {"type": "string"}},
            "required": ["pending_action_id"],
            "additionalProperties": False,
        },
        risk=RiskLevel.L2_COMMIT,
        side_effect=SideEffect.EXTERNAL,
        tier="skill",
        exposed_to_llm=True,
        idempotent=False,
        requires_pending_action=True,
        verifier="whatsapp_message_present",
        domains=["web.whatsapp.com"],
    )

    cancel_spec = ToolSpec(
        name="whatsapp_cancel_prepared",
        description="Cancel a prepared WhatsApp message so it cannot be sent.",
        parameters={
            "type": "object",
            "properties": {"pending_action_id": {"type": "string"}},
            "required": ["pending_action_id"],
            "additionalProperties": False,
        },
        risk=RiskLevel.L0_READ,
        side_effect=SideEffect.NONE,
        tier="skill",
        exposed_to_llm=True,
        idempotent=True,
    )

    async def _prepare(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        return await skill.prepare(
            contact_query=str(args["contact_query"]),
            message=str(args["message"]),
            contact_choice=str(args["contact_choice"]) if "contact_choice" in args else None,
            ctx=ctx,
        )

    async def _send(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        return await skill.commit(pending_action_id=str(args["pending_action_id"]), ctx=ctx)

    async def _cancel(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        return await skill.cancel(pending_action_id=str(args["pending_action_id"]), ctx=ctx)

    registry.register(prepare_spec, _prepare)
    registry.register(send_spec, _send)
    registry.register(cancel_spec, _cancel)
