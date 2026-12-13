from __future__ import annotations

import http.server
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.fakes import InMemoryCancellationToken

from jarvis.adapters.browser import AgentBrowserCliAdapter
from jarvis.contracts import ErrorCode, JarvisError, Locator


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def mock_site_url() -> Iterator[tuple[str, str]]:
    site_dir = Path("tests/browser_local/site").resolve()

    class _DirHandler(_QuietHandler):
        def __init__(self, *args: object, **kwargs: object) -> None:
            super().__init__(*args, directory=str(site_dir), **kwargs)  # type: ignore[arg-type]

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _DirHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        yield f"http://127.0.0.1:{port}/index.html", f"127.0.0.1:{port}"
    finally:
        srv.shutdown()


@pytest.mark.browser_local
async def test_real_agent_browser_on_mock_site(mock_site_url: tuple[str, str]) -> None:
    url, host_port = mock_site_url
    adapter = AgentBrowserCliAdapter(
        allowed_domains=[host_port],
        session="jarvis_local_test",
    )
    tok = InMemoryCancellationToken()
    # Connect/open via agent-browser's managed browser for isolated mock-site test
    payload, _ = await adapter._runner.exec_json(["open", url], token=tok)
    adapter._connected = True
    adapter._token = tok
    assert payload.get("success") is True

    snap = await adapter.snapshot()
    assert snap.refs

    await adapter.fill(Locator(role="textbox", name="Search input textbox"), "Jarvis Test A")
    await adapter.click(Locator(role="button", name="Jarvis Test A"))

    with pytest.raises(JarvisError) as exc_info:
        await adapter.open_url("https://example.com/")
    assert exc_info.value.code == ErrorCode.DOMAIN_NOT_ALLOWED

    await adapter._runner.exec_json(["close"], token=tok)
    await adapter.disconnect()
