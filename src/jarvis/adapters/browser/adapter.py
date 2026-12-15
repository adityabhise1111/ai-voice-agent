from __future__ import annotations

import asyncio
import contextlib
from typing import Any
from urllib.parse import urlparse

from jarvis.adapters.browser.allowlist import check_url_allowed, is_url_allowed
from jarvis.adapters.browser.cli import CommandRunner
from jarvis.adapters.browser.locators import resolve_locator
from jarvis.adapters.browser.parser import ensure_success, parse_snapshot, parse_tabs
from jarvis.contracts import (
    ActionResult,
    BrowserAdapter,
    BrowserTarget,
    CancellationToken,
    ErrorCode,
    JarvisError,
    Locator,
    RefInfo,
    Snapshot,
    TabInfo,
)
from jarvis.observability import AuditWriter


class AgentBrowserCliAdapter(BrowserAdapter):
    """BrowserAdapter backed by pinned `agent-browser` CLI over CDP (no ref leaks)."""

    def __init__(
        self,
        *,
        allowed_domains: list[str] | None = None,
        command_timeout_s: float = 20.0,
        session: str = "jarvis",
        binary: str | None = None,
        runner: CommandRunner | None = None,
        audit: AuditWriter | None = None,
    ) -> None:
        self._allowed_domains = list(allowed_domains or ["web.whatsapp.com"])
        self._session = session
        self._runner = runner or CommandRunner(binary=binary, session=session, timeout_s=command_timeout_s)
        self._audit = audit
        self._connected = False
        self._token: CancellationToken | None = None

    def _audit_cmd(self, cmd: str, args: dict[str, Any] | None = None) -> None:
        if self._audit is not None:
            self._audit.write("adapter_command", {"command": cmd, **(args or {})})

    def _require_connected(self) -> None:
        if not self._connected:
            raise JarvisError(ErrorCode.BROWSER_NOT_CONNECTED, "BrowserAdapter is not connected")

    def set_token(self, token: CancellationToken | None) -> None:
        self._token = token

    async def connect(self, target: BrowserTarget, *, token: CancellationToken) -> None:
        self._token = token
        payload, _ = await self._runner.exec_json(["connect", str(target.cdp_port)], token=token)
        ensure_success(payload)
        self._connected = True
        self._audit_cmd("connect", {"port": target.cdp_port, "session": target.session})

    async def is_connected(self) -> bool:
        return self._connected

    async def tabs(self) -> list[TabInfo]:
        self._require_connected()
        payload, _ = await self._runner.exec_json(["tab", "list"], token=self._token)
        return parse_tabs(payload)

    async def switch_tab(self, tab_id: str) -> None:
        self._require_connected()
        payload, _ = await self._runner.exec_json(["tab", tab_id], token=self._token)
        ensure_success(payload)
        self._audit_cmd("switch_tab", {"tab_id": tab_id})

    async def open_url(self, url: str) -> ActionResult:
        self._require_connected()
        check_url_allowed(url, self._allowed_domains)
        payload, dt = await self._runner.exec_json(["open", url], token=self._token)
        try:
            ensure_success(payload)
        except JarvisError as exc:
            err_low = str(exc).lower()
            if "timeout" in err_low or "timed out" in err_low:
                after = await self.current_url()
                req_host = (urlparse(url).hostname or "").removeprefix("www.")
                cur_host = (urlparse(after).hostname or "").removeprefix("www.")
                if after and req_host and (req_host in cur_host or cur_host in req_host):
                    if not is_url_allowed(after, self._allowed_domains):
                        await self._recover_disallowed_navigation()
                        raise JarvisError(
                            ErrorCode.DOMAIN_NOT_ALLOWED,
                            f"Redirected to disallowed domain: {after}",
                        ) from exc
                    self._audit_cmd("open_url", {"url": url, "partial_timeout": True})
                    return ActionResult(ok=True, url_after=after, duration_s=dt)
            raise
        after = await self.current_url()
        if after and not is_url_allowed(after, self._allowed_domains):
            await self._recover_disallowed_navigation()
            raise JarvisError(
                ErrorCode.DOMAIN_NOT_ALLOWED,
                f"Redirected to disallowed domain: {after}",
            )
        self._audit_cmd("open_url", {"url": url})
        return ActionResult(ok=True, url_after=after, duration_s=dt)

    async def _recover_disallowed_navigation(self) -> None:
        with contextlib.suppress(Exception):
            await self._runner.exec_json(["back"], token=self._token)

    async def current_url(self) -> str:
        self._require_connected()
        payload, _ = await self._runner.exec_json(["get", "url"], token=self._token)
        data = ensure_success(payload)
        return str(data.get("url") or "")

    async def snapshot(
        self,
        *,
        interactive: bool = True,
        compact: bool = True,
        depth: int | None = None,
        scope: str | None = None,
    ) -> Snapshot:
        self._require_connected()
        args = ["snapshot"]
        if interactive:
            args.append("-i")
        if compact:
            args.append("-c")
        if depth is not None:
            args.extend(["-d", str(depth)])
        if scope is not None:
            args.extend(["-s", scope])
        payload, _ = await self._runner.exec_json(args, token=self._token)
        return parse_snapshot(payload, scope=scope)

    async def diff_snapshot(self, *, scope: str | None = None) -> str:
        self._require_connected()
        args = ["diff", "snapshot"]
        if scope is not None:
            args.extend(["-s", scope])
        payload, _ = await self._runner.exec_json(args, token=self._token)
        data = ensure_success(payload)
        return str(data.get("diff") or data.get("snapshot") or "")

    async def resolve(self, loc: Locator, snap: Snapshot) -> list[RefInfo]:
        return resolve_locator(loc, snap)

    async def _resolve_single(self, loc: Locator) -> RefInfo:
        snap = await self.snapshot(scope=loc.scope_selector)
        matches = resolve_locator(loc, snap)
        if not matches:
            snap2 = await self.snapshot(scope=loc.scope_selector)
            matches = resolve_locator(loc, snap2)
        if not matches:
            raise JarvisError(ErrorCode.ELEMENT_NOT_FOUND, f"Element not found: {loc}")
        if len(matches) > 1:
            raise JarvisError(
                ErrorCode.AMBIGUOUS_TARGET,
                f"Multiple elements matched ({len(matches)})",
                details={"candidates": [m.name for m in matches[:10]]},
            )
        return matches[0]

    async def _act_with_retry(
        self,
        cmd_builder: Any,
        *,
        loc: Locator | None,
        commit: bool = False,
    ) -> float:
        attempts = 1 if commit else 2
        last_exc: JarvisError | None = None
        for attempt in range(attempts):
            try:
                ref_str: str | None = None
                if loc is not None:
                    ref_info = await self._resolve_single(loc)
                    ref_str = f"@{ref_info.ref}"
                args = cmd_builder(ref_str)
                payload, dt = await self._runner.exec_json(args, token=self._token)
                ensure_success(payload)
                return dt
            except JarvisError as exc:
                last_exc = exc
                if not commit and "outside the viewport" in str(exc).lower() and ref_str is not None:
                    with contextlib.suppress(Exception):
                        await self._runner.exec_json(["scrollintoview", ref_str], token=self._token)
                    continue
                if (
                    not commit
                    and attempt == 0
                    and exc.code in {ErrorCode.STALE_REF, ErrorCode.ACTION_BLOCKED}
                ):
                    await asyncio.sleep(0.1)
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    async def click(self, loc: Locator, *, commit: bool = False) -> ActionResult:
        self._require_connected()
        if loc.role is None and loc.name is None and loc.name_regex is None and loc.scope_selector:
            payload, dt = await self._runner.exec_json(["click", loc.scope_selector], token=self._token)
            try:
                ensure_success(payload)
            except JarvisError as exc:
                if not commit and "outside the viewport" in str(exc).lower():
                    with contextlib.suppress(Exception):
                        await self._runner.exec_json(
                            ["scrollintoview", loc.scope_selector], token=self._token
                        )
                    payload, dt = await self._runner.exec_json(
                        ["click", loc.scope_selector], token=self._token
                    )
                    ensure_success(payload)
                else:
                    raise
        else:
            dt = await self._act_with_retry(lambda ref: ["click", ref], loc=loc, commit=commit)
        self._audit_cmd("click", {"role": loc.role, "name": loc.name, "commit": commit})
        url_after = await self.current_url()
        if url_after and not is_url_allowed(url_after, self._allowed_domains):
            await self._recover_disallowed_navigation()
            raise JarvisError(
                ErrorCode.DOMAIN_NOT_ALLOWED,
                f"Click navigated to disallowed domain: {url_after}",
            )
        return ActionResult(ok=True, url_after=url_after, duration_s=dt)

    async def fill(self, loc: Locator, text: str, *, commit: bool = False) -> ActionResult:
        self._require_connected()
        dt = await self._act_with_retry(lambda ref: ["fill", ref, text], loc=loc, commit=commit)
        self._audit_cmd("fill", {"role": loc.role, "name": loc.name, "len": len(text)})
        return ActionResult(ok=True, url_after=None, duration_s=dt)

    async def type_text(
        self, loc: Locator | None, text: str, *, delay_ms: int = 0, commit: bool = False
    ) -> ActionResult:
        self._require_connected()
        if loc is not None:
            dt = await self._act_with_retry(lambda ref: ["type", ref, text], loc=loc, commit=commit)
        else:
            payload, dt = await self._runner.exec_json(["keyboard", "type", text], token=self._token)
            ensure_success(payload)
        self._audit_cmd("type_text", {"len": len(text)})
        return ActionResult(ok=True, url_after=None, duration_s=dt)

    async def press(self, key: str, *, commit: bool = False) -> ActionResult:
        self._require_connected()
        payload, dt = await self._runner.exec_json(["press", key], token=self._token)
        ensure_success(payload)
        self._audit_cmd("press", {"key": key, "commit": commit})
        url_after = await self.current_url()
        if url_after and not is_url_allowed(url_after, self._allowed_domains):
            await self._recover_disallowed_navigation()
            raise JarvisError(
                ErrorCode.DOMAIN_NOT_ALLOWED,
                f"Keypress navigated to disallowed domain: {url_after}",
            )
        return ActionResult(ok=True, url_after=url_after, duration_s=dt)

    async def get_text(self, loc: Locator | None = None, scope: str | None = None) -> str:
        self._require_connected()
        if loc is not None:
            ref = await self._resolve_single(loc)
            payload, _ = await self._runner.exec_json(["get", "text", f"@{ref.ref}"], token=self._token)
            data = ensure_success(payload)
            return str(data.get("text") or data.get("value") or "")
        snap = await self.snapshot(interactive=False, compact=True, scope=scope)
        return snap.text

    async def screenshot(self, path: str, *, full_page: bool = False, scope: str | None = None) -> str:
        self._require_connected()
        args = ["screenshot", path]
        if full_page:
            args.append("--full")
        payload, _ = await self._runner.exec_json(args, token=self._token)
        ensure_success(payload)
        self._audit_cmd("screenshot", {"path": path})
        return path

    async def wait_for(
        self, *, text: str | None = None, loc: Locator | None = None, timeout_s: float = 10.0
    ) -> bool:
        self._require_connected()
        if text is not None:
            payload, _ = await self._runner.exec_json(["wait", "--text", text], token=self._token)
            ensure_success(payload)
            return True
        if loc is not None:
            snap = await self.snapshot(scope=loc.scope_selector)
            return bool(resolve_locator(loc, snap))
        return True

    async def close_tab(self, tab_id: str) -> None:
        self._require_connected()
        payload, _ = await self._runner.exec_json(["tab", "close", tab_id], token=self._token)
        ensure_success(payload)

    async def disconnect(self) -> None:
        # Never kills the Jarvis browser.
        self._connected = False
