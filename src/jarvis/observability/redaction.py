from __future__ import annotations

import re
from typing import Any

REDACTED = "[REDACTED]"

_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(?:sk|pk|nvapi|or|ghp|gho|xox[baprs])-[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"(?i)(authorization\s*[:=]\s*)([^\s,;\"']{6,})"),
    re.compile(r"(?i)(cookie\s*[:=]\s*)([^\n;\"']{8,})"),
    re.compile(r"\b[0-9a-fA-F]{32,}\b"),
    re.compile(r"\b[A-Za-z0-9+/]{36,}={0,2}\b"),
    re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
    re.compile(r"(?i)(ws://|wss://|https?://)([^:@/\s]+:[^@/\s]+@)"),
]

_SENSITIVE_KEY_SUBSTRINGS = (
    "api_key",
    "apikey",
    "secret",
    "token",
    "password",
    "authorization",
    "cookie",
)


class Redactor:
    """Redacts secrets, tokens, credentials, and card-like numbers from strings and structures."""

    def redact_str(self, text: str) -> str:
        out = text
        for pat in _PATTERNS:
            out = pat.sub(rf"\1{REDACTED}", out) if pat.groups >= 2 else pat.sub(REDACTED, out)
        return out

    def redact(self, value: Any, *, _key: str | None = None) -> Any:
        if _key is not None:
            kl = _key.lower()
            if any(s in kl for s in _SENSITIVE_KEY_SUBSTRINGS) and not kl.endswith("_env"):
                return REDACTED

        if isinstance(value, str):
            return self.redact_str(value)
        if isinstance(value, dict):
            return {k: self.redact(v, _key=str(k)) for k, v in value.items()}
        if isinstance(value, list):
            return [self.redact(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self.redact(item) for item in value)
        return value
