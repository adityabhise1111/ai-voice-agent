from __future__ import annotations

import jsonschema

from jarvis.contracts import (
    ErrorCode,
    JarvisError,
    LLMToolSpec,
    ToolHandler,
    ToolRegistry,
    ToolSpec,
)


class RuntimeToolRegistry(ToolRegistry):
    """In-memory ToolRegistry enforcing unique names and strict JSON Schemas."""

    def __init__(self) -> None:
        self._tools: dict[str, tuple[ToolSpec, ToolHandler]] = {}

    def register(self, spec: ToolSpec, handler: ToolHandler) -> None:
        if spec.name in self._tools:
            raise ValueError(f"Duplicate tool name: {spec.name!r}")

        jsonschema.Draft202012Validator.check_schema(spec.parameters)
        if (
            spec.parameters.get("type") == "object"
            and spec.parameters.get("additionalProperties") is not False
        ):
            raise ValueError(
                f"Tool {spec.name!r} object schema must set additionalProperties=false"
            )

        self._tools[spec.name] = (spec, handler)

    def get(self, name: str) -> tuple[ToolSpec, ToolHandler]:
        entry = self._tools.get(name)
        if entry is None:
            raise JarvisError(ErrorCode.INVALID_TOOL, f"Unknown tool: {name}")
        return entry

    def llm_tools(self) -> list[LLMToolSpec]:
        return [
            LLMToolSpec(
                name=spec.name,
                description=spec.description,
                parameters=spec.parameters,
            )
            for spec, _ in self._tools.values()
            if spec.exposed_to_llm
        ]

    def names(self) -> list[str]:
        return list(self._tools.keys())
