from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import Response

from app.core.redaction import redact_secrets
from app.db import database
from app.schemas.patch import (
    PatchAuditEntry,
    PatchDecisionRequest,
    PatchDiffResponse,
    PatchResponse,
    PatchTestRunOut,
)
from app.services import patch_service, patch_test_service
from app.services.patch_service import PatchConflictError, PatchNotFoundError
from app.services.run_service import RunNotFoundError, run_manager

router = APIRouter(tags=["Patches"])


def _actor(request: Request) -> str:
    """The authenticated user's name, or the local-user default when auth is off."""
    return getattr(request.state, "actor", None) or patch_service.LOCAL_ACTOR


def _patch_or_404(patch_id: str) -> dict:
    try:
        return patch_service.get_patch(patch_id)
    except PatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Patch not found."
        ) from exc


def _conflict(exc: PatchConflictError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


@router.get("/runs/{run_id}/patches", response_model=list[PatchResponse])
def list_run_patches(run_id: str) -> list[PatchResponse]:
    try:
        run_manager.get_run(run_id)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.") from exc
    return [PatchResponse.model_validate(p) for p in database.list_patches(run_id)]


@router.get("/patches/{patch_id}", response_model=PatchResponse)
def get_patch_endpoint(patch_id: str) -> PatchResponse:
    return PatchResponse.model_validate(_patch_or_404(patch_id))


@router.get("/patches/{patch_id}/diff", response_model=PatchDiffResponse)
def get_patch_diff(patch_id: str) -> PatchDiffResponse:
    patch = _patch_or_404(patch_id)
    # The stored diff is authoritative (it is what diff_sha256 covers); the
    # displayed copy has likely secrets redacted.
    shown, redactions = redact_secrets(patch["diff"])
    return PatchDiffResponse(
        patch_id=patch_id,
        status=patch["status"],
        diff_sha256=patch["diff_sha256"],
        diff=shown,
        redactions=redactions,
    )


@router.get("/patches/{patch_id}/download", response_class=Response)
def download_patch(patch_id: str, request: Request) -> Response:
    """The raw unified diff as a .patch file for `git apply`.

    Unlike the /diff view, nothing is redacted: the file must match the code
    exactly to apply. Its SHA-256 equals the patch's diff_sha256.
    """
    patch = _patch_or_404(patch_id)
    try:
        filename, diff = patch_service.download(patch_id, _actor(request))
    except PatchConflictError as exc:
        raise _conflict(exc) from exc
    body = diff.encode("utf-8")
    return Response(
        content=body,
        media_type="text/x-diff; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Diff-SHA256": patch["diff_sha256"],
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/patches/{patch_id}/validate", response_model=PatchResponse)
def revalidate_patch(patch_id: str) -> PatchResponse:
    _patch_or_404(patch_id)
    return PatchResponse.model_validate(patch_service.revalidate(patch_id))


@router.post("/patches/{patch_id}/approval", response_model=PatchResponse)
def decide_patch(patch_id: str, body: PatchDecisionRequest, request: Request) -> PatchResponse:
    _patch_or_404(patch_id)
    try:
        patch = patch_service.decide(
            patch_id, body.decision, body.diff_sha256, body.comment, actor=_actor(request)
        )
    except PatchConflictError as exc:
        raise _conflict(exc) from exc
    return PatchResponse.model_validate(patch)


@router.post("/patches/{patch_id}/apply", response_model=PatchResponse)
def apply_patch_endpoint(patch_id: str, request: Request) -> PatchResponse:
    _patch_or_404(patch_id)
    try:
        patch = patch_service.apply(patch_id, _actor(request))
    except PatchConflictError as exc:
        raise _conflict(exc) from exc
    return PatchResponse.model_validate(patch)


@router.get("/patches/{patch_id}/audit", response_model=list[PatchAuditEntry])
def get_patch_audit(patch_id: str) -> list[PatchAuditEntry]:
    _patch_or_404(patch_id)
    return [PatchAuditEntry.model_validate(e) for e in database.list_patch_audit(patch_id)]


@router.get("/patches/{patch_id}/tests", response_model=list[PatchTestRunOut])
def list_patch_tests(patch_id: str) -> list[PatchTestRunOut]:
    _patch_or_404(patch_id)
    return [
        PatchTestRunOut.model_validate(r) for r in patch_test_service.list_patch_tests(patch_id)
    ]


@router.post("/patches/{patch_id}/tests", response_model=list[PatchTestRunOut])
def run_patch_tests(patch_id: str) -> list[PatchTestRunOut]:
    """Run the tests before and after the patch in the sandbox (never on the host).

    Blocks until both runs finish (bounded by the sandbox timeout). Without Docker,
    both are recorded as not run with the reason.
    """
    _patch_or_404(patch_id)
    try:
        runs = patch_test_service.run_patch_tests(patch_id)
    except patch_test_service.PatchTestError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return [PatchTestRunOut.model_validate(r) for r in runs]
