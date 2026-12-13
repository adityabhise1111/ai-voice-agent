from __future__ import annotations

from urllib.parse import urlparse

from jarvis.contracts import Message, ProviderCapabilities, Role

_CAPABILITIES_BY_HOST: dict[str, ProviderCapabilities] = {
    "openrouter.ai": ProviderCapabilities(
        supports_tools=True,
        supports_tool_choice_required=True,
        supports_parallel_tool_calls=True,
        single_system_message_only=False,
        max_context_tokens=128000,
    ),
    "integrate.api.nvidia.com": ProviderCapabilities(
        supports_tools=True,
        supports_tool_choice_required=True,
        supports_parallel_tool_calls=True,
        single_system_message_only=True,
        max_context_tokens=128000,
    ),
}

_DEFAULT_CAPABILITIES = ProviderCapabilities(
    supports_tools=True,
    supports_tool_choice_required=False,
    supports_parallel_tool_calls=False,
    single_system_message_only=False,
    max_context_tokens=None,
)


def capabilities_for_base_url(base_url: str) -> ProviderCapabilities:
    host = (urlparse(base_url).hostname or "").lower()
    return _CAPABILITIES_BY_HOST.get(host, _DEFAULT_CAPABILITIES)


def normalize_messages(
    messages: list[Message],
    caps: ProviderCapabilities,
) -> list[Message]:
    """Normalize messages for provider quirks (e.g. merging system messages)."""
    if not caps.single_system_message_only:
        return list(messages)

    system_parts: list[str] = []
    rest: list[Message] = []
    for msg in messages:
        if msg.role == Role.SYSTEM:
            if msg.content:
                system_parts.append(msg.content)
        else:
            rest.append(msg)

    if not system_parts:
        return rest
    merged = Message(role=Role.SYSTEM, content="\n\n".join(system_parts))
    return [merged, *rest]
