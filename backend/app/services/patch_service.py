"""Review, approval and application of stored patch proposals.

Rules (see docs/IMPLEMENTATION_BLUEPRINT.md section 4.6):
- The server computes the authoritative diff hash; the client must echo it,
  which proves the reviewer saw exactly this diff.
- Approval is bound to the patch ID, diff hash and base fingerprint of the
  touched files. Any change to those files makes the patch ``stale``.
- Approval and apply are separate actions. Apply requires a matching approval
  and re-checks the workspace immediately before writing.
- Every decision and apply attempt is written to the audit trail.
"""

import threading
from typing import Any, Literal

from app.db import database
from app.patching.patches import (
    PatchSubmission,
    StalePatchError,
    apply_patch,
    validate_patch,
)
from app.services.run_service import run_manager
from app.services.workspace_service import WorkspaceNotFoundError, resolve_workspace

# There is no authentication yet; every action is attributed to the local user.
LOCAL_ACTOR = "local-user"

_apply_lock = threading.Lock()


class PatchNotFoundError(LookupError):
    pass


class PatchConflictError(RuntimeError):
    """The requested action is not allowed in the patch's current state."""


def get_patch(patch_id: str) -> dict[str, Any]:
    patch = database.get_patch(patch_id)
    if patch is None:
        raise PatchNotFoundError(patch_id)
    return patch


def _submission(patch: dict[str, Any]) -> PatchSubmission:
    return PatchSubmission.model_validate({"summary": patch["summary"], "edits": patch["edits"]})


def revalidate(patch_id: str) -> dict[str, Any]:
    """Re-check a patch against the current workspace; mark it stale if anything changed."""
    patch = get_patch(patch_id)
    if patch["status"] not in ("validated", "approved"):
        return patch

    try:
        workspace = resolve_workspace(patch["workspace_id"])
        validation = validate_patch(workspace, _submission(patch))
    except (WorkspaceNotFoundError, FileNotFoundError):
        database.update_patch(patch_id, status="stale")
        return get_patch(patch_id)

    unchanged = (
        validation.ok
        and validation.diff_sha256 == patch["diff_sha256"]
        and validation.base_fingerprint == patch["base_fingerprint"]
    )
    if not unchanged:
        stored = dict(patch["validation"])
        stored["errors"] = validation.errors or [
            "The files this patch touches changed after it was proposed."
        ]
        database.update_patch(patch_id, status="stale", validation=stored)
    return get_patch(patch_id)


def decide(
    patch_id: str,
    decision: Literal["approve", "reject"],
    diff_sha256: str,
    comment: str | None = None,
    actor: str = LOCAL_ACTOR,
) -> dict[str, Any]:
    patch = get_patch(patch_id)
    action = "approval" if decision == "approve" else "rejection"

    def refuse(reason: str) -> PatchConflictError:
        database.insert_patch_audit(
            patch_id,
            action=action,
            result="refused",
            actor=actor,
            diff_sha256=diff_sha256,
            comment=comment,
            detail=reason,
        )
        return PatchConflictError(reason)

    if patch["status"] != "validated":
        raise refuse(f"Only a validated patch can be reviewed (status is {patch['status']}).")

    if decision == "approve":
        patch = revalidate(patch_id)
        if patch["status"] == "stale":
            raise refuse("The workspace changed; this patch is stale and cannot be approved.")
        if diff_sha256 != patch["diff_sha256"]:
            raise refuse("The diff hash does not match the current patch. Reload and review again.")

    new_status = "approved" if decision == "approve" else "rejected"
    database.update_patch(patch_id, status=new_status)
    database.insert_patch_audit(
        patch_id,
        action=action,
        result=new_status,
        actor=actor,
        diff_sha256=patch["diff_sha256"],
        base_fingerprint=patch["base_fingerprint"],
        comment=comment,
    )
    return get_patch(patch_id)


DOWNLOADABLE_STATUSES = ("validated", "approved", "applied")


def download(patch_id: str, actor: str = LOCAL_ACTOR) -> tuple[str, str]:
    """Return (filename, raw diff) for a patch the user wants to apply elsewhere.

    The file is the exact stored diff, so its SHA-256 equals ``diff_sha256``.
    Invalid, rejected and stale patches are refused. Each download is audited.
    """
    patch = get_patch(patch_id)
    if patch["status"] not in DOWNLOADABLE_STATUSES:
        database.insert_patch_audit(
            patch_id,
            action="download",
            result="refused",
            actor=actor,
            diff_sha256=patch["diff_sha256"],
            detail=f"status {patch['status']}",
        )
        raise PatchConflictError(
            f"A {patch['status']} patch cannot be downloaded; only validated, approved or applied patches can."
        )
    database.insert_patch_audit(
        patch_id,
        action="download",
        result="downloaded",
        actor=actor,
        diff_sha256=patch["diff_sha256"],
        base_fingerprint=patch["base_fingerprint"],
    )
    return f"patch-{patch_id[:8]}.patch", patch["diff"]


def apply(patch_id: str, actor: str = LOCAL_ACTOR) -> dict[str, Any]:
    with _apply_lock:
        patch = get_patch(patch_id)

        def refuse(reason: str, status: str | None = None) -> PatchConflictError:
            if status:
                database.update_patch(patch_id, status=status)
            database.insert_patch_audit(
                patch_id,
                action="apply",
                result="refused",
                actor=actor,
                diff_sha256=patch["diff_sha256"],
                base_fingerprint=patch["base_fingerprint"],
                detail=reason,
            )
            return PatchConflictError(reason)

        if patch["status"] != "approved":
            raise refuse(f"Only an approved patch can be applied (status is {patch['status']}).")

        approvals = [
            entry
            for entry in database.list_patch_audit(patch_id)
            if entry["action"] == "approval" and entry["result"] == "approved"
        ]
        if not approvals or (
            approvals[-1]["diff_sha256"] != patch["diff_sha256"]
            or approvals[-1]["base_fingerprint"] != patch["base_fingerprint"]
        ):
            raise refuse("No approval matches this exact patch.")

        if run_manager.has_active_run(patch["workspace_id"]):
            raise refuse("The workspace has an active run. Wait for it to finish.")

        try:
            workspace = resolve_workspace(patch["workspace_id"])
            apply_patch(
                workspace,
                _submission(patch),
                expected_diff_sha256=patch["diff_sha256"],
                expected_fingerprint=patch["base_fingerprint"],
            )
        except (WorkspaceNotFoundError, FileNotFoundError) as exc:
            raise refuse("The workspace no longer exists.", status="stale") from exc
        except StalePatchError as exc:
            raise refuse(str(exc), status="stale") from exc
        except OSError as exc:
            # apply_patch rolls back partial writes; the approval stays valid for a retry.
            raise refuse("The patch could not be written to the workspace.") from exc

        database.update_patch(patch_id, status="applied")
        database.insert_patch_audit(
            patch_id,
            action="apply",
            result="applied",
            actor=actor,
            diff_sha256=patch["diff_sha256"],
            base_fingerprint=patch["base_fingerprint"],
        )
        return get_patch(patch_id)
