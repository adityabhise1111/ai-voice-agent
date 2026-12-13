from __future__ import annotations

import json
import time
from typing import Any

import httpx

from jarvis.contracts import (
    INVALID_JSON_ARG,
    CancellationToken,
    ErrorCode,
    JarvisError,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMUsage,
    Message,
    ProviderCapabilities,
    Role,
    ToolCall,
)
from jarvis.llm.normalizers import capabilities_for_base_url, normalize_messages
from jarvis.observability import AuditWriter


def _message_to_dict(msg: Message) -> dict[str, Any]:
    out: dict[str, Any] = {"role": msg.role.value}
    if msg.content is not None:
        out["content"] = msg.content
    elif msg.role == Role.ASSISTANT and msg.tool_calls:
        out["content"] = None
    if msg.tool_calls:
        out["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.name,
                    "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                },
            }
            for tc in msg.tool_calls
        ]
    if msg.tool_call_id is not None:
        out["tool_call_id"] = msg.tool_call_id
    if msg.name is not None:
        out["name"] = msg.name
    return out


class OpenAICompatProvider(LLMProvider):
    """OpenAI-compatible Chat Completions provider over httpx."""

    def __init__(
        self,
        *,
        name: str = "openai_compat",
        base_url: str,
        api_key: str,
        model: str,
        extra_headers: dict[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        audit: AuditWriter | None = None,
    ) -> None:
        self.name = name
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._extra_headers = dict(extra_headers or {})
        self._transport = transport
        self._audit = audit
        self._caps = capabilities_for_base_url(self._base_url)

    def capabilities(self) -> ProviderCapabilities:
        return self._caps

    async def chat(self, req: LLMRequest, *, token: CancellationToken) -> LLMResponse:
        token.raise_if_cancelled()
        norm_msgs = normalize_messages(req.messages, self._caps)

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [_message_to_dict(m) for m in norm_msgs],
            "temperature": req.temperature,
            "max_tokens": req.max_output_tokens,
        }
        if req.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in req.tools
            ]
            if req.tool_choice in {"auto", "none", "required"}:
                if req.tool_choice == "required" and not self._caps.supports_tool_choice_required:
                    payload["tool_choice"] = "auto"
                else:
                    payload["tool_choice"] = req.tool_choice
            else:
                payload["tool_choice"] = {"type": "function", "function": {"name": req.tool_choice}}
            if self._caps.supports_parallel_tool_calls:
                payload["parallel_tool_calls"] = req.parallel_tool_calls

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            **self._extra_headers,
        }

        if self._audit is not None:
            self._audit.write(
                "llm_request",
                {"provider": self.name, "model": self._model, "message_count": len(norm_msgs)},
            )

        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=req.timeout_s) as client:
                resp = await client.post(
                    f"{self._base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise JarvisError(
                ErrorCode.PROVIDER_ERROR,
                "LLM provider request timed out",
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise JarvisError(
                ErrorCode.PROVIDER_ERROR,
                f"LLM provider transport error: {type(exc).__name__}",
                retryable=True,
            ) from exc

        latency_s = round(time.perf_counter() - t0, 4)

        if resp.status_code == 429 or resp.status_code >= 500:
            raise JarvisError(
                ErrorCode.PROVIDER_ERROR,
                f"LLM provider HTTP {resp.status_code}",
                retryable=True,
                details={"status_code": resp.status_code},
            )
        if resp.status_code >= 400:
            raise JarvisError(
                ErrorCode.PROVIDER_ERROR,
                f"LLM provider HTTP {resp.status_code}",
                retryable=False,
                details={"status_code": resp.status_code},
            )

        token.raise_if_cancelled()
        body = resp.json()
        choice = body["choices"][0]
        raw_msg = choice["message"]

        parsed_calls: list[ToolCall] = []
        for tc in raw_msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            raw_args = fn.get("arguments", "{}")
            if isinstance(raw_args, dict):
                args_dict = raw_args
            else:
                try:
                    loaded = json.loads(raw_args) if raw_args else {}
                    args_dict = (
                        loaded
                        if isinstance(loaded, dict)
                        else {INVALID_JSON_ARG: str(raw_args)[:200]}
                    )
                except Exception:
                    args_dict = {INVALID_JSON_ARG: str(raw_args)[:200]}
            parsed_calls.append(
                ToolCall(
                    id=str(tc.get("id", "")),
                    name=str(fn.get("name", "")),
                    arguments=args_dict,
                )
            )

        fr_raw = str(choice.get("finish_reason") or "other")
        finish_reason = fr_raw if fr_raw in {"stop", "tool_calls", "length", "error"} else "other"

        usage_raw = body.get("usage")
        usage = (
            LLMUsage(
                prompt_tokens=usage_raw.get("prompt_tokens"),
                completion_tokens=usage_raw.get("completion_tokens"),
            )
            if isinstance(usage_raw, dict)
            else None
        )

        if self._audit is not None:
            self._audit.write(
                "llm_response",
                {
                    "provider": self.name,
                    "model": str(body.get("model", self._model)),
                    "finish_reason": finish_reason,
                    "latency_s": latency_s,
                    "prompt_tokens": usage.prompt_tokens if usage else None,
                    "completion_tokens": usage.completion_tokens if usage else None,
                },
            )

        return LLMResponse(
            message=Message(
                role=Role.ASSISTANT,
                content=raw_msg.get("content"),
                tool_calls=parsed_calls,
            ),
            finish_reason=finish_reason,  # type: ignore[arg-type]
            usage=usage,
            model=str(body.get("model", self._model)),
            provider=self.name,
            latency_s=latency_s,
        )
