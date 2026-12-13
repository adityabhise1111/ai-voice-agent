from __future__ import annotations

import json
from pathlib import Path

import pytest
from tests.fakes import InMemoryCancellationToken

from jarvis.adapters.browser import (
    AgentBrowserCliAdapter,
    CommandRunner,
    ProcessResult,
    check_url_allowed,
    is_url_allowed,
    parse_snapshot,
    parse_tabs,
)
from jarvis.contracts import (
    BrowserTarget,
    CancellationToken,
    ErrorCode,
    JarvisError,
    Locator,
)


class _FakeProcRunner:
    def __init__(self, responses: list[ProcessResult]) -> None:
        self._responses = list(responses)
        self.commands: list[list[str]] = []

    async def run(
        self, args: list[str], *, timeout_s: float, token: CancellationToken | None = None
    ) -> ProcessResult:
        self.commands.append(args)
        return self._responses.pop(0)


@pytest.mark.unit
def test_allowlist_rules() -> None:
    allowed = ["web.whatsapp.com", "127.0.0.1:8080", "*.example.org"]
    assert is_url_allowed("https://web.whatsapp.com/", allowed) is True
    assert is_url_allowed("http://127.0.0.1:8080/test", allowed) is True
    assert is_url_allowed("https://sub.example.org/x", allowed) is True
    assert is_url_allowed("https://example.org/x", allowed) is False
    assert is_url_allowed("https://web.whatsapp.com.evil.example/", allowed) is False
    assert is_url_allowed("https://user:pass@web.whatsapp.com/", allowed) is False
    assert is_url_allowed("javascript:alert(1)", allowed) is False
    assert is_url_allowed("data:text/html,hi", allowed) is False
    assert is_url_allowed("about:blank", allowed) is False
    with pytest.raises(JarvisError) as exc_info:
        check_url_allowed("https://evil.com/", allowed)
    assert exc_info.value.code == ErrorCode.DOMAIN_NOT_ALLOWED


@pytest.mark.unit
def test_parser_v12_samples() -> None:
    snap_json = json.loads(Path("docs/validation/V-12-samples/snapshot.json").read_text(encoding="utf-8"))
    snap = parse_snapshot(snap_json)
    assert "e2" in snap.refs
    assert snap.refs["e2"].role == "textbox"
    assert snap.refs["e2"].name == "Search contacts"

    tabs_json = json.loads(Path("docs/validation/V-12-samples/tab_list.json").read_text(encoding="utf-8"))
    tabs = parse_tabs(tabs_json)
    assert len(tabs) == 1
    assert tabs[0].active is True

    stale_json = json.loads(
        Path("docs/validation/V-12-samples/err_stale_ref.json").read_text(encoding="utf-8")
    )
    from jarvis.adapters.browser import ensure_success

    with pytest.raises(JarvisError) as exc_info:
        ensure_success(stale_json)
    assert exc_info.value.code == ErrorCode.STALE_REF


@pytest.mark.unit
async def test_adapter_commit_never_retries_and_idempotent_retries_once() -> None:
    snap_ok = Path("docs/validation/V-12-samples/snapshot.json").read_text(encoding="utf-8")
    stale_err = Path("docs/validation/V-12-samples/err_stale_ref.json").read_text(encoding="utf-8")
    ok_click = json.dumps({"success": True, "data": {"clicked": "@e3"}})
    ok_url = json.dumps({"success": True, "data": {"url": "https://web.whatsapp.com/"}})

    proc = _FakeProcRunner(
        [
            ProcessResult(0, json.dumps({"success": True, "data": {}}), ""),  # connect
            ProcessResult(0, snap_ok, ""),  # snapshot 1
            ProcessResult(1, stale_err, ""),  # click -> STALE_REF
            ProcessResult(0, snap_ok, ""),  # retry snapshot 2
            ProcessResult(0, ok_click, ""),  # retry click ok
            ProcessResult(0, ok_url, ""),  # current_url
            # commit=True -> NO retry on STALE_REF
            ProcessResult(0, snap_ok, ""),
            ProcessResult(1, stale_err, ""),
        ]
    )
    runner = CommandRunner(binary="agent-browser", runner=proc)
    adapter = AgentBrowserCliAdapter(runner=runner)
    await adapter.connect(BrowserTarget(cdp_port=9333), token=InMemoryCancellationToken())

    res = await adapter.click(Locator(role="button", name="Send"), commit=False)
    assert res.ok is True

    with pytest.raises(JarvisError) as exc_info:
        await adapter.click(Locator(role="button", name="Send"), commit=True)
    assert exc_info.value.code == ErrorCode.STALE_REF
