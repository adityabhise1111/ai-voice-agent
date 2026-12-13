from __future__ import annotations

import httpx

from jarvis.config import JarvisConfig
from jarvis.contracts import LLMProvider
from jarvis.llm.openai_compat import OpenAICompatProvider
from jarvis.observability import AuditWriter


def create_llm_provider(
    config: JarvisConfig,
    *,
    model_override: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    audit: AuditWriter | None = None,
) -> LLMProvider:
    """Construct the configured LLMProvider without leaking secrets."""
    api_key = config.get_secret(config.llm.api_key_env)
    return OpenAICompatProvider(
        name=config.llm.provider,
        base_url=config.llm.base_url,
        api_key=api_key,
        model=model_override or config.llm.model,
        transport=transport,
        audit=audit,
    )
