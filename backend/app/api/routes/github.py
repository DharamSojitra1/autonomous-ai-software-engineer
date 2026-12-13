from fastapi import APIRouter, HTTPException, Request, status

from app.api.routes.patches import _actor, _patch_or_404
from app.schemas.patch import (
    GitHubStatus,
    PullRequestCreate,
    PullRequestOut,
    PullRequestPreview,
    PullRequestTarget,
)
from app.services import github_service
from app.services.github_service import GitHubError

router = APIRouter(tags=["GitHub"])


def _http(exc: GitHubError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("/github/status", response_model=GitHubStatus)
def github_status() -> GitHubStatus:
    """Whether the server has a GitHub token. Never returns the token or its scopes."""
    return GitHubStatus(configured=github_service.configured())


@router.get("/patches/{patch_id}/pull-requests", response_model=list[PullRequestOut])
def list_pull_requests(patch_id: str) -> list[PullRequestOut]:
    _patch_or_404(patch_id)
    return [PullRequestOut.model_validate(p) for p in github_service.list_pull_requests(patch_id)]


@router.post("/patches/{patch_id}/pull-request/preview", response_model=PullRequestPreview)
def preview_pull_request(
    patch_id: str, body: PullRequestTarget, request: Request
) -> PullRequestPreview:
    """Read-only: what a pull request would contain, and whether it is exactly the approved diff."""
    _patch_or_404(patch_id)
    try:
        return PullRequestPreview.model_validate(
            github_service.preview(
                patch_id, body.owner, body.repo, body.base_branch, _actor(request)
            )
        )
    except GitHubError as exc:
        raise _http(exc) from exc


@router.post(
    "/patches/{patch_id}/pull-request",
    response_model=PullRequestOut,
    status_code=status.HTTP_201_CREATED,
)
def create_pull_request(patch_id: str, body: PullRequestCreate, request: Request) -> PullRequestOut:
    """Create a branch and a DRAFT pull request from an approved patch. Never merges."""
    _patch_or_404(patch_id)
    try:
        record = github_service.create_pull_request(
            patch_id,
            owner=body.owner,
            repo=body.repo,
            base_branch=body.base_branch,
            confirm_repo=body.confirm_repo,
            confirm_diff_sha256=body.confirm_diff_sha256,
            actor=_actor(request),
        )
    except GitHubError as exc:
        raise _http(exc) from exc
    return PullRequestOut.model_validate(record)
