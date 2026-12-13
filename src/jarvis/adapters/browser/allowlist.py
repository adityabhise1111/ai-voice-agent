from __future__ import annotations

from urllib.parse import urlparse

from jarvis.contracts import ErrorCode, JarvisError


def is_url_allowed(url: str, allowed_domains: list[str]) -> bool:
    """Host-based allowlist check (CR-09, D-14)."""
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    port = parsed.port

    for entry in allowed_domains:
        entry_l = entry.strip().lower()
        if not entry_l:
            continue
        if entry_l == "*":
            return True
        if ":" in entry_l:
            eh, ep = entry_l.rsplit(":", 1)
            if host == eh and port is not None and str(port) == ep:
                return True
        elif entry_l.startswith("*."):
            suffix = entry_l[1:]  # ".example.com"
            base = entry_l[2:]  # "example.com"
            if host.endswith(suffix) and host != base and port is None:
                return True
        else:
            default_port = (
                port is None or (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
            )
            if host == entry_l and default_port:
                return True
    return False


def check_url_allowed(url: str, allowed_domains: list[str]) -> None:
    if not is_url_allowed(url, allowed_domains):
        raise JarvisError(
            ErrorCode.DOMAIN_NOT_ALLOWED,
            f"Navigation blocked: {url!r} is not in allowed_domains",
        )
