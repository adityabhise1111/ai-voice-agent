from __future__ import annotations

from jarvis.contracts import (
    CancellationToken,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    ProviderCapabilities,
)


class ScriptedLLMProvider(LLMProvider):
    def __init__(
        self,
        responses: list[LLMResponse | Exception],
        *,
        name: str = "scripted",
        caps: ProviderCapabilities | None = None,
    ) -> None:
        self.name = name
        self._responses = list(responses)
        self._caps = caps or ProviderCapabilities(
            supports_tools=True,
            supports_tool_choice_required=True,
            supports_parallel_tool_calls=False,
            single_system_message_only=False,
            max_context_tokens=128000,
        )
        self.requests: list[LLMRequest] = []

    def capabilities(self) -> ProviderCapabilities:
        return self._caps

    async def chat(self, req: LLMRequest, *, token: CancellationToken) -> LLMResponse:
        token.raise_if_cancelled()
        self.requests.append(req)
        if not self._responses:
            raise RuntimeError("ScriptedLLMProvider ran out of scripted responses")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
