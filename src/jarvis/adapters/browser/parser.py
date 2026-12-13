from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from jarvis.contracts import ErrorCode, JarvisError, RefInfo, Snapshot, TabInfo, new_id

_SNAP_LINE_RE = re.compile(r'-\s+\S+\s+"([^"]+)"\s+\[.*?ref=(e\d+)')


def map_error_code(error_msg: str, code_field: str | None = None) -> ErrorCode:
    """Map agent-browser V-12 error JSON to Jarvis ErrorCode."""
    msg = error_msg.lower()
    cf = (code_field or "").lower()
    if "unknown ref" in msg or "could not locate element" in msg or "stale" in msg:
        return ErrorCode.STALE_REF
    if (
        cf in {"not_editable", "action_blocked"}
        or "covered" in msg
        or "disabled" in msg
        or "not visible" in msg
    ):
        return ErrorCode.ACTION_BLOCKED
    if "not connected" in msg or "connection refused" in msg or "no browser" in msg:
        return ErrorCode.BROWSER_NOT_CONNECTED
    if "timeout" in msg or "timed out" in msg:
        return ErrorCode.TIMEOUT
    return ErrorCode.INTERNAL


def ensure_success(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("success") is True:
        data = payload.get("data")
        return dict(data) if isinstance(data, dict) else {}
    err_msg = str(payload.get("error") or "Unknown agent-browser error")
    code_field = payload.get("code")
    err_code = map_error_code(err_msg, str(code_field) if code_field is not None else None)
    raise JarvisError(
        err_code,
        err_msg[:300],
        retryable=(err_code in {ErrorCode.STALE_REF, ErrorCode.TIMEOUT}),
    )


def parse_snapshot(payload: dict[str, Any], *, scope: str | None = None) -> Snapshot:
    data = ensure_success(payload)
    snap_text = str(data.get("snapshot") or "")
    text_names: dict[str, str] = {}
    for m in _SNAP_LINE_RE.finditer(snap_text):
        text_names[m.group(2)] = m.group(1)

    raw_refs = data.get("refs") or {}
    refs: dict[str, RefInfo] = {}
    if isinstance(raw_refs, dict):
        for ref_key, info in raw_refs.items():
            if not isinstance(info, dict):
                continue
            rk = str(ref_key)
            name = info.get("name")
            if not name and rk in text_names:
                name = text_names[rk]
            refs[rk] = RefInfo(
                ref=rk,
                role=str(info.get("role") or "unknown"),
                name=name,
                value=info.get("value"),
                states=list(info.get("states") or []),
            )
    return Snapshot(
        snapshot_id=new_id(),
        taken_at=datetime.now(UTC),
        url=str(data.get("origin") or data.get("url") or ""),
        scope=scope,
        text=snap_text,
        refs=refs,
        truncated=bool(data.get("truncated", False)),
    )


def parse_tabs(payload: dict[str, Any]) -> list[TabInfo]:
    data = ensure_success(payload)
    raw_tabs = data.get("tabs") or []
    tabs: list[TabInfo] = []
    for item in raw_tabs:
        if not isinstance(item, dict):
            continue
        tabs.append(
            TabInfo(
                tab_id=str(item.get("tabId") or item.get("targetId") or item.get("index") or ""),
                url=str(item.get("url") or ""),
                title=str(item.get("title") or ""),
                active=bool(item.get("active", False)),
            )
        )
    return tabs
