# ADR-0001: Use `httpx` for the LLM Provider Client

- **Status:** Accepted
- **Date:** 2026-12-13
- **Stage:** S5

## Context
`TECHNOLOGY-DECISIONS.md` §5.2 delegates the choice between the `openai` Python SDK and `httpx` to an ADR.

## Decision
Use `httpx.AsyncClient` directly for `OpenAICompatProvider`.

## Rationale
- Minimal dependency surface and full control over timeouts, headers, and error mapping (`429`/`5xx`/timeouts -> `PROVIDER_ERROR(retryable=True)`).
- `httpx.MockTransport` enables deterministic, zero-network recorded-fixture tests and contract conformance tests without monkeypatching SDK internals.

## Revisit Trigger
If a future provider requires non-HTTP transports or complex streaming SSE framing that `httpx` makes cumbersome.
