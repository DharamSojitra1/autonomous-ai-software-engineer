from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.config import get_settings


class RunCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str = Field(min_length=1, max_length=64)
    task: str = Field(min_length=1)
    mode: Literal["investigate", "fix"] = "investigate"

    def validated_task(self) -> str:
        task = self.task.strip()
        limit = get_settings().agent_max_task_chars
        if not task:
            raise ValueError("Task cannot be empty.")
        if len(task) > limit:
            raise ValueError(f"Task is too long (max {limit} characters).")
        return task


class FindingOut(BaseModel):
    title: str
    explanation: str
    path: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    status: Literal["verified", "hypothesis"]


class ReportOut(BaseModel):
    summary: str
    findings: list[FindingOut]
    relevant_files: list[str]
    suggested_next_steps: list[str]
    verification_notes: list[str]
    stop_reason: str | None = None


class RunResponse(BaseModel):
    id: str
    workspace_id: str
    task: str
    mode: Literal["investigate", "fix"] = "investigate"
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    model: str | None
    created_at: str
    updated_at: str
    report: ReportOut | None = None
    error: str | None = None
    stats: dict[str, Any] | None = None


class RunEventOut(BaseModel):
    id: int
    type: str
    data: dict[str, Any]
    created_at: str


class RunEventsResponse(BaseModel):
    run_id: str
    status: str
    events: list[RunEventOut]
