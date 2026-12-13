from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from jarvis.contracts.safety import CancellationToken

INVALID_JSON_ARG = "__invalid_json__"


class Role(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    role: Role
    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None


class LLMToolSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    description: str
    parameters: dict[str, Any]


class LLMRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    messages: list[Message]
    tools: list[LLMToolSpec] = Field(default_factory=list)
    tool_choice: Literal["auto", "none", "required"] | str = "auto"
    temperature: float = 0.2
    max_output_tokens: int = 800
    parallel_tool_calls: bool = False
    timeout_s: float = 45.0


class LLMUsage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LLMResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    message: Message
    finish_reason: Literal["stop", "tool_calls", "length", "error", "other"]
    usage: LLMUsage | None = None
    model: str
    provider: str
    latency_s: float


class ProviderCapabilities(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    supports_tools: bool
    supports_tool_choice_required: bool
    supports_parallel_tool_calls: bool
    single_system_message_only: bool
    max_context_tokens: int | None = None


@runtime_checkable
class LLMProvider(Protocol):
    name: str

    def capabilities(self) -> ProviderCapabilities: ...
    async def chat(self, req: LLMRequest, *, token: CancellationToken) -> LLMResponse: ...
