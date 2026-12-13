from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from jarvis.contracts.safety import CancellationToken


class BrowserTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cdp_host: str = "127.0.0.1"
    cdp_port: int
    session: str = "jarvis"


class TabInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tab_id: str
    url: str
    title: str
    active: bool


class RefInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ref: str
    role: str
    name: str | None = None
    value: str | None = None
    states: list[str] = Field(default_factory=list)


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    snapshot_id: str
    taken_at: datetime
    url: str
    scope: str | None = None
    text: str
    refs: dict[str, RefInfo] = Field(default_factory=dict)
    truncated: bool = False


class Locator(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    role: str | None = None
    name: str | None = None
    name_regex: str | None = None
    nth: int | None = None
    scope_selector: str | None = None
    within_text: str | None = None


class ActionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ok: bool
    url_after: str | None = None
    duration_s: float
    warnings: list[str] = Field(default_factory=list)


@runtime_checkable
class BrowserAdapter(Protocol):
    async def connect(self, target: BrowserTarget, *, token: CancellationToken) -> None: ...
    async def is_connected(self) -> bool: ...
    async def tabs(self) -> list[TabInfo]: ...
    async def switch_tab(self, tab_id: str) -> None: ...
    async def open_url(self, url: str) -> ActionResult: ...
    async def current_url(self) -> str: ...
    async def snapshot(
        self,
        *,
        interactive: bool = True,
        compact: bool = True,
        depth: int | None = None,
        scope: str | None = None,
    ) -> Snapshot: ...
    async def diff_snapshot(self, *, scope: str | None = None) -> str: ...
    async def resolve(self, loc: Locator, snap: Snapshot) -> list[RefInfo]: ...
    async def click(self, loc: Locator) -> ActionResult: ...
    async def fill(self, loc: Locator, text: str) -> ActionResult: ...
    async def type_text(self, loc: Locator | None, text: str, *, delay_ms: int = 0) -> ActionResult: ...
    async def press(self, key: str) -> ActionResult: ...
    async def get_text(self, loc: Locator | None = None, scope: str | None = None) -> str: ...
    async def screenshot(
        self, path: str, *, full_page: bool = False, scope: str | None = None
    ) -> str: ...
    async def wait_for(
        self, *, text: str | None = None, loc: Locator | None = None, timeout_s: float = 10.0
    ) -> bool: ...
    async def close_tab(self, tab_id: str) -> None: ...
    async def disconnect(self) -> None: ...


@runtime_checkable
class BrowserLauncher(Protocol):
    async def ensure_running(
        self, *, binary: str | None, profile_dir: str, port: int, token: CancellationToken
    ) -> BrowserTarget: ...
    async def is_alive(self, port: int) -> bool: ...
    async def stop(self, port: int) -> None: ...
