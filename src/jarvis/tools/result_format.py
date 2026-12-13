from __future__ import annotations

from jarvis.contracts import ToolResult


def format_for_llm(result: ToolResult) -> str:
    """Format a ToolResult into <= 1,500 chars of compact JSON for the LLM."""
    return result.to_llm_content()
