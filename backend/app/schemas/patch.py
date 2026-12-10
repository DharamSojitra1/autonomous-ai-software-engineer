from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PatchStatus = Literal["validated", "invalid", "approved", "rejected", "applied", "stale"]


class PatchFileOut(BaseModel):
    path: str
    change: Literal["modified", "created"]
    additions: int
    deletions: int
    is_test: bool


class PatchValidationOut(BaseModel):
    ok: bool
    errors: list[str]
    warnings: list[str]
    files: list[PatchFileOut]


class PatchResponse(BaseModel):
    id: str
    run_id: str
    workspace_id: str
    status: PatchStatus
    summary: str
    validation: PatchValidationOut
    diff_sha256: str
    created_at: str
    updated_at: str


class PatchDiffResponse(BaseModel):
    patch_id: str
    status: PatchStatus
    diff_sha256: str
    diff: str
    redactions: int


class PatchDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    diff_sha256: str = Field(min_length=64, max_length=64)
    comment: str | None = Field(default=None, max_length=2_000)


class PatchAuditEntry(BaseModel):
    id: int
    action: str
    result: str
    actor: str
    diff_sha256: str | None
    comment: str | None
    detail: str | None
    created_at: str


class PatchTestRunOut(BaseModel):
    """One sandbox test run for a patch: 'before' (workspace as is) or 'after' (patched copy)."""

    id: int
    patch_id: str
    phase: Literal["before", "after"]
    diff_sha256: str
    ran: bool
    outcome: str | None
    result: dict | None
    output: str
    output_truncated: bool
    reason: str | None
    seconds: float
    created_at: str
