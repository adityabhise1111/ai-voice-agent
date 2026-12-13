from __future__ import annotations

import re
import secrets
from typing import Any
from urllib.parse import quote_plus

from jarvis.contracts import (
    BrowserLauncher,
    BrowserTarget,
    ErrorCode,
    Evidence,
    ExecutionContext,
    JarvisError,
    Locator,
    RiskLevel,
    SideEffect,
    ToolOutput,
    ToolRegistry,
    ToolSpec,
)


def _wrap_untrusted(text: str, *, offset: int = 0, max_chars: int = 6000) -> str:
    bid = secrets.token_hex(4)
    start = max(0, offset)
    excerpt = text[start : start + max_chars]
    more = (
        f" (truncated; total={len(text)} chars, use offset={start + max_chars} for more)"
        if start + max_chars < len(text)
        else ""
    )
    return f"<<UNTRUSTED_PAGE_CONTENT id={bid}{more}>>\n{excerpt}\n<<END id={bid}>>"


async def _ensure_browser(ctx: ExecutionContext, launcher: BrowserLauncher | None) -> Any:
    browser = ctx.adapters.browser
    if browser is None:
        raise JarvisError(ErrorCode.ADAPTER_UNAVAILABLE, "BrowserAdapter not configured")
    if not await browser.is_connected():
        if launcher is not None:
            target = await launcher.ensure_running(
                binary=ctx.config.browser.browser_binary or None,
                profile_dir=ctx.config.browser.profile_dir,
                port=ctx.config.browser.cdp_port,
                token=ctx.cancel,
            )
        else:
            target = BrowserTarget(
                cdp_host=ctx.config.browser.cdp_host,
                cdp_port=ctx.config.browser.cdp_port,
                session=ctx.config.browser.session_name,
            )
        await browser.connect(target, token=ctx.cancel)
    return browser


def register_browser_primitives(
    registry: ToolRegistry,
    *,
    launcher: BrowserLauncher | None = None,
) -> None:
    """Register LLM-exposed browser navigation, search, and read tools."""

    async def _browser_search(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        browser = await _ensure_browser(ctx, launcher)
        query = str(args["query"]).strip()
        engine = str(args.get("engine", "google")).lower()
        url = (
            f"https://duckduckgo.com/?q={quote_plus(query)}"
            if engine == "duckduckgo"
            else f"https://www.google.com/search?q={quote_plus(query)}"
        )
        res = await browser.open_url(url)
        snap = await browser.snapshot(interactive=True, compact=True)
        return ToolOutput(
            data={
                "url": res.url_after or url,
                "page_excerpt": _wrap_untrusted(snap.text),
            },
            evidence=[Evidence(kind="url", summary=f"Searched {engine} for {query!r}")],
        )

    async def _browser_open(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        browser = await _ensure_browser(ctx, launcher)
        url = str(args["url"]).strip()
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"
        res = await browser.open_url(url)
        snap = await browser.snapshot(interactive=True, compact=True)
        return ToolOutput(
            data={"url": res.url_after or url, "page_excerpt": _wrap_untrusted(snap.text)},
            evidence=[Evidence(kind="url", summary=f"Opened {res.url_after or url}")],
        )

    async def _browser_snapshot(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        browser = await _ensure_browser(ctx, launcher)
        raw_scope = str(args["scope"]).strip() if args.get("scope") else ""
        scope = None if raw_scope.lower() in {"", "page", "document", "window", "all"} else raw_scope
        offset = int(args.get("offset") or 0)
        interactive = bool(args.get("interactive", False))
        try:
            snap = await browser.snapshot(interactive=interactive, compact=True, scope=scope)
        except JarvisError:
            if scope is not None:
                snap = await browser.snapshot(interactive=interactive, compact=True, scope=None)
            else:
                raise
        return ToolOutput(
            data={"url": snap.url, "page_excerpt": _wrap_untrusted(snap.text, offset=offset)},
            evidence=[Evidence(kind="snapshot_excerpt", summary=f"Snapshot of {snap.url}")],
        )

    async def _browser_click(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        browser = await _ensure_browser(ctx, launcher)
        name = str(args["name"]).strip()
        role = str(args["role"]) if args.get("role") else None
        loc = Locator(role=role, name=name, nth=0)
        try:
            res = await browser.click(loc)
        except JarvisError:
            fuzzy = Locator(role=role, name_regex=f"(?i){re.escape(name)}", nth=0)
            res = await browser.click(fuzzy)
        snap = await browser.snapshot(interactive=False, compact=True)
        return ToolOutput(
            data={"url": res.url_after or snap.url, "page_excerpt": _wrap_untrusted(snap.text)},
            evidence=[Evidence(kind="text", summary=f"Clicked {args['name']!r}")],
        )

    async def _browser_fill(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        browser = await _ensure_browser(ctx, launcher)
        loc = Locator(
            role=str(args["role"]) if args.get("role") else None,
            name=str(args["name"]),
            nth=0,
        )
        await browser.fill(loc, str(args["text"]))
        return ToolOutput(
            data={"filled": args["name"]},
            evidence=[Evidence(kind="text", summary=f"Filled {args['name']!r}")],
        )

    async def _browser_press(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        browser = await _ensure_browser(ctx, launcher)
        res = await browser.press(str(args["key"]))
        return ToolOutput(
            data={"url": res.url_after, "pressed": args["key"]},
            evidence=[Evidence(kind="text", summary=f"Pressed {args['key']!r}")],
        )

    registry.register(
        ToolSpec(
            name="browser_search",
            description="Open the browser and search the web for a query (Google or DuckDuckGo).",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 200},
                    "engine": {"type": "string", "enum": ["google", "duckduckgo"]},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L1_INTERACT,
            side_effect=SideEffect.LOCAL_UI,
            tier="primitive",
            idempotent=True,
            timeout_s=60.0,
        ),
        _browser_search,
    )

    registry.register(
        ToolSpec(
            name="browser_open",
            description="Open a website URL in the visible Jarvis browser.",
            parameters={
                "type": "object",
                "properties": {"url": {"type": "string", "minLength": 1, "maxLength": 500}},
                "required": ["url"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L1_INTERACT,
            side_effect=SideEffect.LOCAL_UI,
            tier="primitive",
            idempotent=True,
            timeout_s=60.0,
        ),
        _browser_open,
    )

    registry.register(
        ToolSpec(
            name="browser_snapshot",
            description=(
                "Read visible text (titles, prices) and interactive elements of the current "
                "browser tab. Use offset to read further down long pages."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "scope": {"type": "string"},
                    "offset": {"type": "integer", "minimum": 0},
                    "interactive": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            risk=RiskLevel.L0_READ,
            side_effect=SideEffect.NONE,
            tier="primitive",
            idempotent=True,
            timeout_s=60.0,
        ),
        _browser_snapshot,
    )

    registry.register(
        ToolSpec(
            name="browser_click",
            description="Click an element on the current page by its accessible name and optional role.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "minLength": 1},
                    "role": {"type": "string"},
                },
                "required": ["name"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L1_INTERACT,
            side_effect=SideEffect.LOCAL_UI,
            tier="primitive",
            idempotent=True,
            timeout_s=60.0,
        ),
        _browser_click,
    )

    registry.register(
        ToolSpec(
            name="browser_fill",
            description="Fill text into a textbox/input on the current page by accessible name.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "minLength": 1},
                    "text": {"type": "string"},
                    "role": {"type": "string"},
                },
                "required": ["name", "text"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L1_INTERACT,
            side_effect=SideEffect.LOCAL_UI,
            tier="primitive",
            idempotent=True,
        ),
        _browser_fill,
    )

    registry.register(
        ToolSpec(
            name="browser_press",
            description="Press a keyboard key (e.g. 'Enter') in the browser.",
            parameters={
                "type": "object",
                "properties": {"key": {"type": "string", "minLength": 1}},
                "required": ["key"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L1_INTERACT,
            side_effect=SideEffect.LOCAL_UI,
            tier="primitive",
            idempotent=True,
        ),
        _browser_press,
    )
