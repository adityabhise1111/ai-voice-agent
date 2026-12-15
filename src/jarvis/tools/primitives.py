from __future__ import annotations

import asyncio
import re
import secrets
from typing import Any, Literal
from urllib.parse import quote_plus, urljoin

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

_HINT_RE = re.compile(r'\s+hint="[^"]*"')
_NOISE_ATTRS_RE = re.compile(
    r"\s+(?:focusable|clickable|\[tabindex\]|\[cursor:[^\]]+\]|\[onclick\])+"
)
_SKIP_EXACT = frozenset(
    {
        "- generic",
        "- row",
        "- paragraph",
        "- contentinfo",
        "- MenuListPopup",
        "- form",
        "- group",
        "- list",
        '- StaticText "Price, product page"',
        '- StaticText "FREE delivery "',
        '- StaticText "Or fastest delivery "',
    }
)
_SKIP_PREFIXES = (
    "- image ",
    "- LineBreak ",
    "- Video ",
    "- option ",
    '- button "View Sponsored',
    '- button "Leave feedback',
    '- StaticText "Up to ',
    '- StaticText "(',
    '- link "Rated ',
    '- button "Filters"',
    '- combobox "Sort by:"',
)


def _condense_snapshot(text: str) -> str:
    """Strip structural boilerplate and hint attributes while keeping text, prices, and refs."""
    out: list[str] = []
    prev_text = ""
    for raw in text.splitlines():
        ln = raw.strip()
        if not ln or ln in _SKIP_EXACT or ln.startswith(_SKIP_PREFIXES):
            continue
        ln = _HINT_RE.sub("", ln)
        ln = _NOISE_ATTRS_RE.sub("", ln).strip()
        if ln in _SKIP_EXACT or ln.startswith(_SKIP_PREFIXES) or ln == "- generic":
            continue
        # Deduplicate StaticText repeating the exact parent link/heading text
        if ln.startswith('- StaticText "') and ln.endswith('"'):
            inner = ln[14:-1]
            if inner and inner in prev_text:
                continue
            prev_text = inner
        else:
            prev_text = ln
        out.append(ln)
    joined = "\n".join(out)
    # On search pages, jump past filter/header noise to "- heading \"Results\"" if present
    marker = '- heading "Results"'
    idx = joined.find(marker)
    if idx > 0:
        return joined[idx:]
    return joined


def _ev(
    kind: Literal["snapshot_excerpt", "text", "url", "screenshot_path", "hash", "count"],
    summary: str,
) -> Evidence:
    return Evidence(kind=kind, summary=summary[:280])


def _short_url(url: str) -> str:
    return url if len(url) <= 120 else url[:120]


def _wrap_untrusted(text: str, *, offset: int = 0, max_chars: int = 950) -> str:
    bid = secrets.token_hex(4)
    condensed = _condense_snapshot(text)
    start = max(0, offset)
    excerpt = condensed[start : start + max_chars]
    more = (
        f" (more available; total={len(condensed)}, offset={start + max_chars})"
        if start + max_chars < len(condensed)
        else ""
    )
    return f"<<UNTRUSTED_PAGE_CONTENT id={bid}{more}>>\n{excerpt}\n<<END id={bid}>>"


async def _ensure_browser(ctx: ExecutionContext, launcher: BrowserLauncher | None) -> Any:
    browser = ctx.adapters.browser
    if browser is None:
        raise JarvisError(ErrorCode.ADAPTER_UNAVAILABLE, "BrowserAdapter not configured")
    if hasattr(browser, "set_token"):
        browser.set_token(ctx.cancel)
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
                "url": _short_url(res.url_after or url),
                "page_excerpt": _wrap_untrusted(snap.text),
            },
            evidence=[_ev("url", f"Searched {engine} for {query!r}")],
        )

    async def _browser_open(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        browser = await _ensure_browser(ctx, launcher)
        url = str(args["url"]).strip()
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"
        res = await browser.open_url(url)
        final_url = res.url_after or url
        if "amazon." in final_url and "/s" in final_url:
            try:
                snap = await browser.snapshot(interactive=False, compact=True, scope="#search")
            except JarvisError:
                snap = await browser.snapshot(interactive=True, compact=True)
        else:
            snap = await browser.snapshot(interactive=True, compact=True)
        return ToolOutput(
            data={"url": _short_url(final_url), "page_excerpt": _wrap_untrusted(snap.text)},
            evidence=[_ev("url", f"Opened {final_url}")],
        )

    async def _browser_snapshot(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        browser = await _ensure_browser(ctx, launcher)
        raw_scope = str(args["scope"]).strip() if args.get("scope") else ""
        scope = None if raw_scope.lower() in {"", "page", "document", "window", "all"} else raw_scope
        if scope is None:
            cur_url = await browser.current_url()
            if "amazon." in cur_url and "/s" in cur_url:
                scope = "#search"
            elif "amazon." in cur_url and "/dp/" in cur_url:
                scope = "#dp"
        offset = int(args.get("offset") or 0)
        try:
            snap = await browser.snapshot(interactive=False, compact=True, scope=scope)
        except JarvisError:
            if scope is not None:
                snap = await browser.snapshot(interactive=False, compact=True, scope=None)
            else:
                raise
        return ToolOutput(
            data={"url": _short_url(snap.url), "page_excerpt": _wrap_untrusted(snap.text, offset=offset)},
            evidence=[_ev("snapshot_excerpt", f"Snapshot of {snap.url}")],
        )

    async def _browser_click(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        browser = await _ensure_browser(ctx, launcher)
        ref = str(args.get("ref") or "").strip()
        name = str(args.get("name") or "").strip()
        role = str(args["role"]) if args.get("role") else None
        nth = int(args.get("nth") or 0)
        url_before = await browser.current_url()
        tabs_before = await browser.tabs()
        href_target: str | None = None
        if ref:
            ref_tok = ref if ref.startswith("@") else f"@{ref}"
            if hasattr(browser, "_runner"):
                try:
                    attr_p, _ = await browser._runner.exec_json(["get", "attr", ref_tok, "href"])
                    raw_href = str((attr_p.get("data") or {}).get("value") or "").strip()
                    if raw_href and not raw_href.startswith(("#", "javascript:")):
                        href_target = urljoin(url_before, raw_href)
                except Exception:
                    href_target = None
            res = await browser.click(Locator(scope_selector=ref_tok))
        elif name:
            loc = Locator(role=role, name=name, nth=nth)
            try:
                res = await browser.click(loc)
            except JarvisError:
                fuzzy = Locator(role=role, name_regex=f"(?i){re.escape(name)}", nth=nth)
                res = await browser.click(fuzzy)
        else:
            raise JarvisError(ErrorCode.INVALID_ARGS, "browser_click requires 'ref' or 'name'")
        await asyncio.sleep(1.0)
        tabs_after = await browser.tabs()
        if len(tabs_after) > len(tabs_before):
            await browser.switch_tab(tabs_after[-1].tab_id)
        cur_url = await browser.current_url() or res.url_after or ""
        if href_target and cur_url == url_before and len(tabs_after) == len(tabs_before):
            await browser.open_url(href_target)
            cur_url = await browser.current_url() or href_target
        if "amazon." in cur_url and "/s" in cur_url:
            try:
                snap = await browser.snapshot(interactive=False, compact=True, scope="#search")
            except JarvisError:
                snap = await browser.snapshot(interactive=True, compact=True)
        elif "amazon." in cur_url and "/dp/" in cur_url:
            try:
                snap = await browser.snapshot(interactive=False, compact=True, scope="#dp")
            except JarvisError:
                snap = await browser.snapshot(interactive=True, compact=True)
        else:
            snap = await browser.snapshot(interactive=True, compact=True)
        label = ref or name
        return ToolOutput(
            data={"url": _short_url(cur_url or snap.url), "page_excerpt": _wrap_untrusted(snap.text)},
            evidence=[_ev("text", f"Clicked {label!r}")],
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
            evidence=[_ev("text", f"Filled {args['name']!r}")],
        )

    async def _browser_press(args: dict[str, Any], ctx: ExecutionContext) -> ToolOutput:
        browser = await _ensure_browser(ctx, launcher)
        res = await browser.press(str(args["key"]))
        return ToolOutput(
            data={"url": res.url_after, "pressed": args["key"]},
            evidence=[_ev("text", f"Pressed {args['key']!r}")],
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
            description=(
                "Click an element on the current page by its snapshot ref (e.g. 'e25789', preferred) "
                "or by its accessible name, optional role, and optional nth index."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "ref": {"type": "string", "minLength": 1},
                    "name": {"type": "string", "minLength": 1},
                    "role": {"type": "string"},
                    "nth": {"type": "integer", "minimum": 0},
                },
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
