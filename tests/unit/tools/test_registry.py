from __future__ import annotations

import pytest

from jarvis.contracts import ErrorCode, JarvisError, RiskLevel, SideEffect, ToolOutput, ToolSpec
from jarvis.tools import RuntimeToolRegistry


async def _noop(args: dict, ctx: object) -> ToolOutput:
    return ToolOutput(data={"ok": True})


@pytest.mark.unit
def test_registry_register_duplicate_and_schema_validation() -> None:
    reg = RuntimeToolRegistry()
    spec = ToolSpec(
        name="t_read",
        description="read",
        parameters={
            "type": "object",
            "properties": {"q": {"type": "string"}},
            "required": ["q"],
            "additionalProperties": False,
        },
        risk=RiskLevel.L0_READ,
        side_effect=SideEffect.NONE,
        tier="skill",
        idempotent=True,
    )
    reg.register(spec, _noop)
    assert reg.names() == ["t_read"]
    assert len(reg.llm_tools()) == 1

    with pytest.raises(ValueError):
        reg.register(spec, _noop)

    bad_ap = spec.model_copy(
        update={
            "name": "t_bad_ap",
            "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
        }
    )
    with pytest.raises(ValueError):
        reg.register(bad_ap, _noop)

    hidden = spec.model_copy(update={"name": "t_hidden", "exposed_to_llm": False})
    reg.register(hidden, _noop)
    assert [t.name for t in reg.llm_tools()] == ["t_read"]

    with pytest.raises(JarvisError) as exc_info:
        reg.get("missing")
    assert exc_info.value.code == ErrorCode.INVALID_TOOL
