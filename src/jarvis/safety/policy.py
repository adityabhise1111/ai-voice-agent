from __future__ import annotations

import fnmatch
import tomllib
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field

from jarvis.contracts import (
    PolicyDecision,
    PolicyEngine,
    PolicyResult,
    RiskLevel,
    TaskContext,
    ToolSpec,
)

_STRICTNESS = {
    PolicyDecision.ALLOW: 0,
    PolicyDecision.REQUIRE_APPROVAL: 1,
    PolicyDecision.DENY: 2,
}


def _parse_decision(raw: str) -> PolicyDecision:
    mapping = {
        "allow": PolicyDecision.ALLOW,
        "require_approval": PolicyDecision.REQUIRE_APPROVAL,
        "deny": PolicyDecision.DENY,
    }
    key = raw.strip().lower()
    if key not in mapping:
        raise ValueError(f"Unknown policy decision: {raw!r}")
    return mapping[key]


class PolicyRule(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    tool: str
    decision: str
    require_domain: str | None = None
    args_url_host_not_in: list[str] | None = Field(default=None, alias="args.url_host_not_in")


class PolicyFileModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    defaults: dict[str, str]
    rules: list[PolicyRule] = Field(default_factory=list)


class RuntimePolicyEngine(PolicyEngine):
    """PolicyEngine implementing CR-02 (collect all matching rules; strictest wins)."""

    def __init__(
        self,
        policy_data: PolicyFileModel,
        *,
        allowed_domains: list[str] | None = None,
    ) -> None:
        self._allowed_domains = {d.lower() for d in (allowed_domains or ["web.whatsapp.com"])}
        self._defaults: dict[RiskLevel, PolicyDecision] = {}
        for k, v in policy_data.defaults.items():
            try:
                risk = RiskLevel(k)
            except ValueError as exc:
                raise ValueError(f"Unknown risk level in policy defaults: {k!r}") from exc
            dec = _parse_decision(v)
            if risk == RiskLevel.L2_COMMIT and dec == PolicyDecision.ALLOW:
                raise ValueError("Policy cannot relax L2_COMMIT default to allow")
            if risk == RiskLevel.L3_DESTRUCTIVE and dec != PolicyDecision.DENY:
                raise ValueError("Policy cannot relax L3_DESTRUCTIVE default from deny")
            self._defaults[risk] = dec

        for risk in RiskLevel:
            if risk not in self._defaults:
                if risk == RiskLevel.L3_DESTRUCTIVE:
                    self._defaults[risk] = PolicyDecision.DENY
                elif risk == RiskLevel.L2_COMMIT:
                    self._defaults[risk] = PolicyDecision.REQUIRE_APPROVAL
                else:
                    self._defaults[risk] = PolicyDecision.ALLOW

        self._rules: list[tuple[str, PolicyRule, PolicyDecision]] = []
        for idx, rule in enumerate(policy_data.rules):
            dec = _parse_decision(rule.decision)
            if rule.tool == "whatsapp_send_prepared" and dec == PolicyDecision.ALLOW:
                raise ValueError("Policy rule cannot relax L2 tool 'whatsapp_send_prepared' to allow")
            self._rules.append((f"rule_{idx + 1}", rule, dec))

    @classmethod
    def from_file(cls, path: Path | str, *, allowed_domains: list[str] | None = None) -> RuntimePolicyEngine:
        p = Path(path)
        with p.open("rb") as f:
            raw = tomllib.load(f)
        # Flatten dotted key `args.url_host_not_in` if TOML parsed it as nested dict.
        if isinstance(raw.get("rules"), list):
            normalized_rules = []
            for r in raw["rules"]:
                if isinstance(r, dict) and "args" in r and isinstance(r["args"], dict):
                    r = dict(r)
                    args_tbl = r.pop("args")
                    for ak, av in args_tbl.items():
                        r[f"args.{ak}"] = av
                normalized_rules.append(r)
            raw["rules"] = normalized_rules
        model = PolicyFileModel.model_validate(raw)
        return cls(model, allowed_domains=allowed_domains)

    def _rule_matches(self, rule: PolicyRule, spec: ToolSpec, args: dict[str, Any]) -> bool:
        if not fnmatch.fnmatch(spec.name, rule.tool):
            return False
        if rule.require_domain is not None and rule.require_domain.lower() not in {
            d.lower() for d in spec.domains
        }:
            return False
        if rule.args_url_host_not_in is not None:
            url_val = args.get("url")
            if not isinstance(url_val, str) or not url_val.strip():
                return False
            host = (urlparse(url_val).hostname or "").lower()
            allowed_hosts = {h.lower() for h in rule.args_url_host_not_in}
            if host in allowed_hosts:
                return False
        return True

    def evaluate(self, spec: ToolSpec, args: dict[str, Any], ctx: TaskContext) -> PolicyResult:
        # Domain allowlist check on tool's declared domains
        if "*" not in self._allowed_domains:
            for dom in spec.domains:
                if dom.lower() not in self._allowed_domains:
                    return PolicyResult(
                        decision=PolicyDecision.DENY,
                        reason=f"Tool domain {dom!r} is not in allowed_domains",
                        rule_id="domain_allowlist",
                    )

        default_dec = self._defaults[spec.risk]
        best_dec = default_dec
        best_rule_id: str | None = None

        for rule_id, rule, dec in self._rules:
            if self._rule_matches(rule, spec, args):
                # Never allow a rule to relax L2/L3 below their risk default
                if spec.risk in {RiskLevel.L2_COMMIT, RiskLevel.L3_DESTRUCTIVE} and (
                    _STRICTNESS[dec] < _STRICTNESS[default_dec]
                ):
                    continue
                if _STRICTNESS[dec] > _STRICTNESS[best_dec]:
                    best_dec = dec
                    best_rule_id = rule_id
                elif best_rule_id is None and dec == best_dec:
                    best_rule_id = rule_id

        return PolicyResult(
            decision=best_dec,
            reason=f"Evaluated {spec.risk.value} -> {best_dec.value}",
            rule_id=best_rule_id,
        )
