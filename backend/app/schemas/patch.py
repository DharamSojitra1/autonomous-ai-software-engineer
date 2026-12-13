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


class PullRequestTarget(BaseModel):
    """Where a pull request would go. Validated again server-side before any GitHub call."""

    owner: str = Field(min_length=1, max_length=39)
    repo: str = Field(min_length=1, max_length=100)
    base_branch: str = Field(min_length=1, max_length=200)


class PullRequestCreate(PullRequestTarget):
    confirm_repo: str = Field(min_length=1, max_length=140, description="Must equal owner/repo.")
    confirm_diff_sha256: str = Field(
        min_length=64, max_length=64, description="The approved diff hash."
    )


class PullRequestPlanFile(BaseModel):
    path: str
    change: str
    additions: int
    deletions: int


class PullRequestPreview(BaseModel):
    owner: str
    repo: str
    base_branch: str
    base_sha: str
    branch: str
    title: str
    body: str
    draft: bool
    files: list[PullRequestPlanFile]
    diff_matches: bool
    diff_sha256: str
    errors: list[str]
    ok: bool


class PullRequestOut(BaseModel):
    id: int
    patch_id: str
    owner: str
    repo: str
    base_branch: str
    branch: str
    number: int
    url: str
    draft: bool
    actor: str
    created_at: str


class GitHubStatus(BaseModel):
    configured: bool
