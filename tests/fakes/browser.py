from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from tests.fakes.clock import FakeClock

from jarvis.contracts import (
    ActionResult,
    BrowserAdapter,
    BrowserLauncher,
    BrowserTarget,
    CancellationToken,
    ErrorCode,
    JarvisError,
    Locator,
    RefInfo,
    Snapshot,
    TabInfo,
    new_id,
)


@dataclass
class FakeBrowserState:
    url: str
    snapshot_text: str
    refs: dict[str, RefInfo] = field(default_factory=dict)
    title: str = "Mock Page"
    on: dict[tuple[str, str], str | ErrorCode] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)


class FakeBrowserAdapter(BrowserAdapter):
    """State-machine fake implementing BrowserAdapter without ref leaks."""

    def __init__(
        self,
        states: dict[str, FakeBrowserState] | None = None,
        *,
        initial_state: str = "default",
        allowed_domains: list[str] | None = None,
        clock: FakeClock | None = None,
    ) -> None:
        self._clock = clock or FakeClock()
        self._allowed = allowed_domains or ["web.whatsapp.com"]
        self._states = states or {
            "default": FakeBrowserState(
                url="https://web.whatsapp.com/",
                snapshot_text='- textbox "Search" [ref=e1]\n- button "Send" [ref=e2]',
                refs={
                    "e1": RefInfo(ref="e1", role="textbox", name="Search"),
                    "e2": RefInfo(ref="e2", role="button", name="Send"),
                },
            )
        }
        self._current_state = initial_state
        self._connected = False
        self._tabs: list[TabInfo] = [
            TabInfo(
                tab_id="t1",
                url=self._states[self._current_state].url,
                title=self._states[self._current_state].title,
                active=True,
            )
        ]
        self.actions: list[tuple[str, dict[str, Any]]] = []
        self.injected_errors: dict[str, ErrorCode] = {}

    def _ensure_connected(self) -> None:
        if not self._connected:
            raise JarvisError(ErrorCode.BROWSER_NOT_CONNECTED, "Browser not connected")

    def _check_domain(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            raise JarvisError(ErrorCode.DOMAIN_NOT_ALLOWED, f"Disallowed scheme: {parsed.scheme}")
        host = (parsed.hostname or "").lower()
        port = parsed.port
        for entry in self._allowed:
            entry_l = entry.lower()
            if ":" in entry_l:
                eh, ep = entry_l.rsplit(":", 1)
                if host == eh and str(port) == ep:
                    return
            elif entry_l.startswith("*."):
                suffix = entry_l[1:]
                if host.endswith(suffix) and host != suffix.lstrip("."):
                    return
            else:
                if host == entry_l and port is None:
                    return
        raise JarvisError(ErrorCode.DOMAIN_NOT_ALLOWED, f"Domain not allowed: {host}")

    async def connect(self, target: BrowserTarget, *, token: CancellationToken) -> None:
        token.raise_if_cancelled()
        self.actions.append(("connect", {"port": target.cdp_port, "session": target.session}))
        self._connected = True

    async def is_connected(self) -> bool:
        return self._connected

    async def tabs(self) -> list[TabInfo]:
        self._ensure_connected()
        return list(self._tabs)

    async def switch_tab(self, tab_id: str) -> None:
        self._ensure_connected()
        found = False
        updated: list[TabInfo] = []
        for t in self._tabs:
            if t.tab_id == tab_id:
                found = True
                updated.append(t.model_copy(update={"active": True}))
            else:
                updated.append(t.model_copy(update={"active": False}))
        if not found:
            raise JarvisError(ErrorCode.ELEMENT_NOT_FOUND, f"Tab not found: {tab_id}")
        self._tabs = updated

    async def open_url(self, url: str) -> ActionResult:
        self._ensure_connected()
        self._check_domain(url)
        self.actions.append(("open_url", {"url": url}))
        st = self._states[self._current_state]
        st.url = url
        self._tabs[0] = self._tabs[0].model_copy(update={"url": url})
        return ActionResult(ok=True, url_after=url, duration_s=0.01)

    async def current_url(self) -> str:
        self._ensure_connected()
        return self._states[self._current_state].url

    async def snapshot(
        self,
        *,
        interactive: bool = True,
        compact: bool = True,
        depth: int | None = None,
        scope: str | None = None,
    ) -> Snapshot:
        self._ensure_connected()
        if "snapshot" in self.injected_errors:
            raise JarvisError(self.injected_errors.pop("snapshot"), "Injected snapshot error")
        st = self._states[self._current_state]
        self.actions.append(("snapshot", {"scope": scope}))
        return Snapshot(
            snapshot_id=new_id(),
            taken_at=self._clock.now(),
            url=st.url,
            scope=scope,
            text=st.snapshot_text,
            refs=dict(st.refs),
            truncated=False,
        )

    async def diff_snapshot(self, *, scope: str | None = None) -> str:
        self._ensure_connected()
        return self._states[self._current_state].snapshot_text

    async def resolve(self, loc: Locator, snap: Snapshot) -> list[RefInfo]:
        matches: list[RefInfo] = []
        for ref_info in snap.refs.values():
            if loc.role and ref_info.role != loc.role:
                continue
            if loc.name is not None and ref_info.name != loc.name:
                continue
            if loc.name_regex is not None and not re.search(loc.name_regex, ref_info.name or ""):
                continue
            matches.append(ref_info)
        if loc.nth is not None:
            if 0 <= loc.nth < len(matches):
                return [matches[loc.nth]]
            return []
        return matches

    async def _resolve_single(self, loc: Locator) -> RefInfo:
        snap = await self.snapshot(scope=loc.scope_selector)
        matches = await self.resolve(loc, snap)
        if not matches:
            raise JarvisError(ErrorCode.ELEMENT_NOT_FOUND, f"No element for {loc}")
        if len(matches) > 1:
            raise JarvisError(
                ErrorCode.AMBIGUOUS_TARGET,
                f"Multiple elements ({len(matches)}) for {loc}",
                details={"candidates": [m.name for m in matches]},
            )
        return matches[0]

    def _apply_rule(self, action: str, key: str) -> None:
        st = self._states[self._current_state]
        outcome = st.on.get((action, key))
        if isinstance(outcome, ErrorCode):
            raise JarvisError(outcome, f"Injected {outcome.value} on {action}:{key}")
        if isinstance(outcome, str) and outcome in self._states:
            self._current_state = outcome

    async def click(self, loc: Locator) -> ActionResult:
        self._ensure_connected()
        ref = await self._resolve_single(loc)
        self.actions.append(("click", {"role": ref.role, "name": ref.name}))
        self._apply_rule("click", ref.name or ref.ref)
        return ActionResult(ok=True, url_after=self._states[self._current_state].url, duration_s=0.01)

    async def fill(self, loc: Locator, text: str) -> ActionResult:
        self._ensure_connected()
        ref = await self._resolve_single(loc)
        self.actions.append(("fill", {"role": ref.role, "name": ref.name, "text": text}))
        self._states[self._current_state].texts[ref.ref] = text
        self._apply_rule("fill", ref.name or ref.ref)
        return ActionResult(ok=True, url_after=self._states[self._current_state].url, duration_s=0.01)

    async def type_text(self, loc: Locator | None, text: str, *, delay_ms: int = 0) -> ActionResult:
        self._ensure_connected()
        target_name = None
        if loc is not None:
            ref = await self._resolve_single(loc)
            target_name = ref.name or ref.ref
            self._states[self._current_state].texts[ref.ref] = text
        self.actions.append(("type_text", {"target": target_name, "text": text}))
        self._apply_rule("type_text", target_name or "")
        return ActionResult(ok=True, url_after=self._states[self._current_state].url, duration_s=0.01)

    async def press(self, key: str) -> ActionResult:
        self._ensure_connected()
        self.actions.append(("press", {"key": key}))
        self._apply_rule("press", key)
        return ActionResult(ok=True, url_after=self._states[self._current_state].url, duration_s=0.01)

    async def get_text(self, loc: Locator | None = None, scope: str | None = None) -> str:
        self._ensure_connected()
        st = self._states[self._current_state]
        if loc is not None:
            ref = await self._resolve_single(loc)
            if ref.ref in st.texts:
                return st.texts[ref.ref]
            if ref.value is not None:
                return ref.value
            return ref.name or ""
        return st.snapshot_text

    async def screenshot(self, path: str, *, full_page: bool = False, scope: str | None = None) -> str:
        self._ensure_connected()
        self.actions.append(("screenshot", {"path": path}))
        return path

    async def wait_for(
        self, *, text: str | None = None, loc: Locator | None = None, timeout_s: float = 10.0
    ) -> bool:
        self._ensure_connected()
        st = self._states[self._current_state]
        if text is not None:
            return text in st.snapshot_text
        if loc is not None:
            snap = await self.snapshot(scope=loc.scope_selector)
            return bool(await self.resolve(loc, snap))
        return True

    async def close_tab(self, tab_id: str) -> None:
        self._ensure_connected()
        self._tabs = [t for t in self._tabs if t.tab_id != tab_id]

    async def disconnect(self) -> None:
        self._connected = False


class FakeBrowserLauncher(BrowserLauncher):
    def __init__(self, alive: bool = True) -> None:
        self._alive = alive
        self.started_calls: list[dict[str, Any]] = []
        self.stopped_ports: list[int] = []

    async def ensure_running(
        self, *, binary: str | None, profile_dir: str, port: int, token: CancellationToken
    ) -> BrowserTarget:
        token.raise_if_cancelled()
        self.started_calls.append({"binary": binary, "profile_dir": profile_dir, "port": port})
        self._alive = True
        return BrowserTarget(cdp_host="127.0.0.1", cdp_port=port, session="jarvis")

    async def is_alive(self, port: int) -> bool:
        return self._alive

    async def stop(self, port: int) -> None:
        self._alive = False
        self.stopped_ports.append(port)
