from __future__ import annotations

import pytest
from tests.fakes import FakeBrowserAdapter, InMemoryCancellationToken

from jarvis.contracts import BrowserTarget, ErrorCode, JarvisError, Locator


@pytest.fixture
def browser_adapter() -> FakeBrowserAdapter:
    return FakeBrowserAdapter()


@pytest.mark.contract
async def test_browser_connect_snapshot_resolve_and_allowlist(
    browser_adapter: FakeBrowserAdapter,
) -> None:
    tok = InMemoryCancellationToken()
    assert await browser_adapter.is_connected() is False
    await browser_adapter.connect(BrowserTarget(cdp_port=9333), token=tok)
    assert await browser_adapter.is_connected() is True

    snap = await browser_adapter.snapshot()
    matches = await browser_adapter.resolve(Locator(role="textbox", name="Search"), snap)
    assert len(matches) == 1

    await browser_adapter.fill(Locator(role="textbox", name="Search"), "Aditya")
    assert await browser_adapter.get_text(Locator(role="textbox", name="Search")) == "Aditya"

    with pytest.raises(JarvisError) as exc_info:
        await browser_adapter.open_url("https://evil.example.com/")
    assert exc_info.value.code == ErrorCode.DOMAIN_NOT_ALLOWED

    await browser_adapter.disconnect()
    assert await browser_adapter.is_connected() is False
