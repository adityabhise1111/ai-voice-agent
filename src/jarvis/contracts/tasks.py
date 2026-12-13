from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field

from jarvis.contracts.common import Outcome
from jarvis.contracts.safety import CancellationToken
from jarvis.contracts.voice import Transcript

if TYPE_CHECKING:
    from jarvis.contracts.tools import ToolResult


class UserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task_id: str
    text: str
    source: Literal["voice", "console"]
    received_at: datetime
    transcript: Transcript | None = None


class TaskContext(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    task_id: str
    request: UserRequest
    started_at: datetime
    deadline: datetime
    step: int = 0
    cancel: CancellationToken
    last_task_summary: str | None = None


class TaskResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task_id: str
    outcome: Outcome
    spoken_summary: str
    tool_results: list[ToolResult] = Field(default_factory=list)
