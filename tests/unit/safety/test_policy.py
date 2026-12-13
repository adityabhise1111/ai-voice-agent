from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from tests.fakes import InMemoryCancellationToken

from jarvis.contracts import (
    PolicyDecision,
    RiskLevel,
    SideEffect,
    TaskContext,
    ToolSpec,
    UserRequest,
)
from jarvis.safety import RuntimePolicyEngine


def _ctx() -> TaskContext:
    now = datetime.now(UTC)
    return TaskContext(
        task_id="t1",
        request=UserRequest(task_id="t1", text="hi", source="console", received_at=now),
        started_at=now,
        deadline=now + timedelta(seconds=60),
        cancel=InMemoryCancellationToken(),
    )


def _spec(name: str, risk: RiskLevel, domains: list[str] | None = None) -> ToolSpec:
    return ToolSpec(
        name=name,
        description="test",
        parameters={"type": "object", "properties": {}, "additionalProperties": False},
        risk=risk,
        side_effect=SideEffect.EXTERNAL if risk == RiskLevel.L2_COMMIT else SideEffect.NONE,
        tier="skill",
        idempotent=(risk != RiskLevel.L2_COMMIT),
        domains=domains or [],
    )


@pytest.mark.unit
def test_example_policy_loads_and_evaluates() -> None:
    engine = RuntimePolicyEngine.from_file(Path("config/policy.example.toml"))
    res_l0 = engine.evaluate(_spec("whatsapp_cancel_prepared", RiskLevel.L0_READ), {}, _ctx())
    assert res_l0.decision == PolicyDecision.ALLOW

    res_l2 = engine.evaluate(
        _spec("whatsapp_send_prepared", RiskLevel.L2_COMMIT, ["web.whatsapp.com"]), {}, _ctx()
    )
    assert res_l2.decision == PolicyDecision.REQUIRE_APPROVAL

    res_l3 = engine.evaluate(_spec("danger", RiskLevel.L3_DESTRUCTIVE), {}, _ctx())
    assert res_l3.decision == PolicyDecision.DENY


@pytest.mark.unit
def test_policy_url_host_not_in_rule(tmp_path: Path) -> None:
    p = tmp_path / "p_host.toml"
    p.write_text(
        '[defaults]\nL1_INTERACT = "allow"\n'
        '[[rules]]\ntool = "browser_*"\nargs.url_host_not_in = ["web.whatsapp.com"]\ndecision = "deny"\n',
        encoding="utf-8",
    )
    engine = RuntimePolicyEngine.from_file(p)
    res_bad_url = engine.evaluate(
        _spec("browser_open", RiskLevel.L1_INTERACT), {"url": "https://evil.com/"}, _ctx()
    )
    assert res_bad_url.decision == PolicyDecision.DENY


@pytest.mark.unit
def test_policy_rejects_relaxing_l2_l3_and_unknown_fields(tmp_path: Path) -> None:
    bad_l2 = tmp_path / "p1.toml"
    bad_l2.write_text('[defaults]\nL2_COMMIT = "allow"\n', encoding="utf-8")
    with pytest.raises(ValueError):
        RuntimePolicyEngine.from_file(bad_l2)

    bad_l3 = tmp_path / "p2.toml"
    bad_l3.write_text('[defaults]\nL3_DESTRUCTIVE = "require_approval"\n', encoding="utf-8")
    with pytest.raises(ValueError):
        RuntimePolicyEngine.from_file(bad_l3)

    bad_field = tmp_path / "p3.toml"
    bad_field.write_text('[defaults]\nL0_READ = "allow"\nunknown = 1\n', encoding="utf-8")
    with pytest.raises(ValueError):
        RuntimePolicyEngine.from_file(bad_field)


@pytest.mark.unit
def test_policy_strictest_wins_across_matching_rules(tmp_path: Path) -> None:
    p = tmp_path / "p.toml"
    p.write_text(
        '[defaults]\nL1_INTERACT = "allow"\n'
        '[[rules]]\ntool = "browser_*"\ndecision = "require_approval"\n'
        '[[rules]]\ntool = "browser_open"\ndecision = "deny"\n',
        encoding="utf-8",
    )
    engine = RuntimePolicyEngine.from_file(p)
    res = engine.evaluate(_spec("browser_open", RiskLevel.L1_INTERACT), {}, _ctx())
    assert res.decision == PolicyDecision.DENY
    assert res.rule_id == "rule_2"
