from __future__ import annotations

import httpx

from jarvis.config import JarvisConfig
from jarvis.contracts import LLMProvider
from jarvis.llm.openai_compat import OpenAICompatProvider
from jarvis.observability import AuditWriter


def create_llm_provider(
    config: JarvisConfig,
    *,
    provider_override: str | None = None,
    base_url_override: str | None = None,
    api_key_env_override: str | None = None,
    model_override: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    audit: AuditWriter | None = None,
) -> LLMProvider:
    """Construct the configured LLMProvider without leaking secrets."""
    api_key = config.get_secret(api_key_env_override or config.llm.api_key_env)
    return OpenAICompatProvider(
        name=provider_override or config.llm.provider,
        base_url=base_url_override or config.llm.base_url,
        api_key=api_key,
        model=model_override or config.llm.model,
        transport=transport,
        audit=audit,
    )
