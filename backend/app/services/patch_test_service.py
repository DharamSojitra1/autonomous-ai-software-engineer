"""Run a proposed patch's tests in the sandbox: once on the workspace as it is
("before", to show the bug reproduces) and once with the patch applied to a
scratch copy ("after"). The workspace itself is never modified.

Results are evidence for the reviewer, not a gate: approval stays a human decision.
Without Docker both phases are recorded as not run, with the reason.
"""

import threading
from collections.abc import Callable
from typing import Any

from app.core.metrics import metrics
from app.db import database
from app.patching.patches import PatchSubmission, validate_patch
from app.sandbox import runner as sandbox_runner
from app.sandbox.policy import build_pytest_command
from app.services.workspace_service import WorkspaceNotFoundError, resolve_workspace

TESTABLE_STATUSES = ("validated", "approved")

# One sandbox test run at a time: each one can use the full CPU/memory budget.
_test_lock = threading.Lock()


class PatchTestError(RuntimeError):
    """Tests cannot be run for this patch right now."""


def run_patch_tests(
    patch_id: str, *, emit: Callable[[str, dict[str, Any]], None] | None = None
) -> list[dict[str, Any]]:
    """Run before/after tests for a stored patch and record both results."""
    patch = database.get_patch(patch_id)
    if patch is None:
        raise LookupError(patch_id)
    if patch["status"] not in TESTABLE_STATUSES:
        raise PatchTestError(
            f"Tests can only be run for a validated or approved patch (status: {patch['status']})."
        )
    if not _test_lock.acquire(blocking=False):
        raise PatchTestError("Another sandbox test run is in progress. Try again when it finishes.")
    try:
        try:
            workspace = resolve_workspace(patch["workspace_id"])
        except (WorkspaceNotFoundError, FileNotFoundError) as exc:
            raise PatchTestError("The workspace no longer exists.") from exc

        submission = PatchSubmission.model_validate(
            {"summary": patch["summary"], "edits": patch["edits"]}
        )
        validation = validate_patch(workspace, submission)
        if not validation.ok or validation.diff_sha256 != patch["diff_sha256"]:
            raise PatchTestError(
                "The workspace changed since this patch was proposed; re-check it first."
            )

        if emit:
            emit("tests_started", {"patch_id": patch_id})
        command = build_pytest_command()
        before = sandbox_runner.run_tests(workspace, command)
        if before.ran:
            after = sandbox_runner.run_tests(workspace, command, overrides=validation.updated)
        else:
            after = before  # same reason; do not probe Docker twice
        for phase, run in (("before", before), ("after", after)):
            outcome = run.result.outcome if run.result else "not_run"
            metrics.inc("ai_swe_sandbox_runs_total", phase=phase, outcome=outcome)
        ids = [
            database.insert_patch_test_run(
                patch_id, phase=phase, diff_sha256=patch["diff_sha256"], run=run.to_dict()
            )
            for phase, run in (("before", before), ("after", after))
        ]
    finally:
        _test_lock.release()

    runs = [r for r in database.list_patch_test_runs(patch_id) if r["id"] in ids]
    if emit:
        emit(
            "tests_finished",
            {
                "patch_id": patch_id,
                "before": before.result.outcome if before.result else "not run",
                "after": after.result.outcome if after.result else "not run",
                "reason": before.reason or after.reason,
            },
        )
    return runs


def list_patch_tests(patch_id: str) -> list[dict[str, Any]]:
    if database.get_patch(patch_id) is None:
        raise LookupError(patch_id)
    return database.list_patch_test_runs(patch_id)
