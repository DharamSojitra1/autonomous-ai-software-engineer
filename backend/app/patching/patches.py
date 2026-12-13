"""Patch proposals: structured edits, validation, unified diffs, and apply.

A patch is a list of structured edits ``(path, old_text, new_text)``. Each edit
replaces exactly one occurrence of ``old_text``; an empty ``old_text`` creates
a new file. Edits are applied *in memory* against the current workspace
contents, so validating a proposal never modifies the workspace. Only
``apply_patch`` writes, and only when the touched files are unchanged since
validation (same base fingerprint).
"""

import difflib
import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from pydantic import BaseModel, ConfigDict, Field

from app.agent.report import normalize_path
from app.config import get_settings
from app.services.repository_service import (
    IGNORED_DIRS,
    IGNORED_FILES,
    UnsafeRepositoryPathError,
    resolve_workspace_path,
)

PATCH_TOOL_NAME = "submit_patch"
REDACTION_MARKER = "[REDACTED"
_LINE_NUMBER_PREFIX = re.compile(r"^\s*\d+\| ", re.MULTILINE)


class FileEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=1024, description="Workspace-relative file path.")
    old_text: str = Field(
        max_length=20_000,
        description=(
            "Exact existing text to replace (copied from the file, including indentation). "
            "Must match exactly once. Use an empty string to create a new file."
        ),
    )
    new_text: str = Field(max_length=20_000, description="Replacement text.")


class PatchSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(
        min_length=1, max_length=2_000, description="What the patch changes and why."
    )
    edits: list[FileEdit] = Field(min_length=1, max_length=50)


def patch_tool_schema() -> dict:
    return {
        "type": "function",
        "function": {
            "name": PATCH_TOOL_NAME,
            "description": (
                "Submit a proposed patch as structured edits. It is validated but NOT applied; "
                "a human reviews it. Include a regression test that fails before the fix."
            ),
            "parameters": PatchSubmission.model_json_schema(),
        },
    }


@dataclass
class FileChange:
    path: str
    change: str  # "modified" | "created"
    additions: int
    deletions: int
    is_test: bool


@dataclass
class PatchValidation:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    files: list[FileChange] = field(default_factory=list)
    diff: str = ""
    diff_sha256: str = ""
    base_fingerprint: str = ""
    updated: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "files": [vars(f) for f in self.files],
        }


class StalePatchError(RuntimeError):
    """The files a patch touches changed after it was validated/approved."""


def is_test_path(path: str) -> bool:
    pure = PurePosixPath(path)
    return (
        "tests" in pure.parts
        or "test" in pure.parts
        or pure.name.startswith("test_")
        or pure.name.endswith("_test.py")
    )


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _fingerprint(originals: dict[str, str | None]) -> str:
    items = sorted(
        (path, _sha256(text) if text is not None else "absent") for path, text in originals.items()
    )
    return _sha256(json.dumps(items))


def _diff_lines(lines: list[str]) -> list[str]:
    fixed: list[str] = []
    for line in lines:
        if line.endswith("\n"):
            fixed.append(line)
        else:
            fixed.append(line + "\n")
            fixed.append("\\ No newline at end of file\n")
    return fixed


def unified_diff(path: str, original: str | None, updated: str) -> str:
    before = (original or "").splitlines(keepends=True)
    after = updated.splitlines(keepends=True)
    lines = difflib.unified_diff(
        before,
        after,
        fromfile=f"a/{path}" if original is not None else "/dev/null",
        tofile=f"b/{path}",
        n=3,
    )
    return "".join(_diff_lines(list(lines)))


def _protected(path: str) -> bool:
    parts = PurePosixPath(path).parts
    name = parts[-1] if parts else ""
    return (
        any(part in IGNORED_DIRS for part in parts)
        or name in IGNORED_FILES
        or name.startswith(".env")
    )


def _read_original(workspace: Path, path: str, max_bytes: int) -> str | None:
    target = resolve_workspace_path(workspace, path)
    if not target.exists():
        return None
    if not target.is_file():
        raise ValueError(f"{path} is not a regular file.")
    if target.stat().st_size > max_bytes:
        raise ValueError(f"{path} is larger than the editable size limit.")
    try:
        return target.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path} is binary or not UTF-8 text and cannot be edited.") from exc


def validate_patch(workspace: Path, submission: PatchSubmission) -> PatchValidation:
    """Check a proposal against the current workspace without modifying it."""
    settings = get_settings()
    max_bytes = settings.max_read_file_size_kb * 1024
    result = PatchValidation(ok=False)

    if len(submission.edits) > settings.max_patch_edits:
        result.errors.append(f"Too many edits (max {settings.max_patch_edits}).")
        return result

    originals: dict[str, str | None] = {}
    current: dict[str, str] = {}

    for index, edit in enumerate(submission.edits, start=1):
        label = f"Edit {index} ({edit.path})"
        path = normalize_path(edit.path)

        if not path or path.startswith("/") or "\\" in edit.path:
            result.errors.append(f"{label}: invalid path.")
            continue
        if _protected(path):
            result.errors.append(f"{label}: this path is protected and cannot be edited.")
            continue
        if "\x00" in edit.new_text:
            result.errors.append(f"{label}: new_text contains a NUL byte.")
            continue
        if REDACTION_MARKER in edit.old_text or REDACTION_MARKER in edit.new_text:
            result.errors.append(
                f"{label}: edits cannot include redacted text ([REDACTED]); edit other lines."
            )
            continue
        if edit.old_text == edit.new_text:
            result.errors.append(f"{label}: old_text and new_text are identical.")
            continue

        if path not in originals:
            try:
                originals[path] = _read_original(workspace, path, max_bytes)
            except (UnsafeRepositoryPathError, ValueError) as exc:
                result.errors.append(f"{label}: {exc}")
                continue
            if originals[path] is not None:
                current[path] = originals[path]  # type: ignore[assignment]

        if edit.old_text == "":
            if path in current:
                result.errors.append(
                    f"{label}: old_text is empty but the file already exists. "
                    "Use old_text to replace existing text."
                )
                continue
            current[path] = edit.new_text
            continue

        if path not in current:
            result.errors.append(f"{label}: file does not exist. Use empty old_text to create it.")
            continue

        content = current[path]
        old_text, new_text = edit.old_text, edit.new_text
        occurrences = content.count(old_text)
        if occurrences == 0 and "\r\n" in content and "\r\n" not in old_text:
            old_text, new_text = old_text.replace("\n", "\r\n"), new_text.replace("\n", "\r\n")
            occurrences = content.count(old_text)

        if occurrences == 0:
            hint = (
                " It looks like it includes read_file line-number prefixes (like '   12| '); "
                "remove them."
                if _LINE_NUMBER_PREFIX.search(edit.old_text)
                else ""
            )
            result.errors.append(
                f"{label}: old_text was not found. Read the file again and copy the exact text, "
                f"including indentation.{hint}"
            )
            continue
        if occurrences > 1:
            result.errors.append(
                f"{label}: old_text matches {occurrences} times. Include more surrounding lines "
                "so it matches exactly once."
            )
            continue
        current[path] = content.replace(old_text, new_text, 1)

    if result.errors:
        return result

    changed = {p: text for p, text in current.items() if text != originals.get(p)}
    if not changed:
        result.errors.append("The edits produce no change.")
        return result
    if len(changed) > settings.max_patch_files:
        result.errors.append(f"Too many files changed (max {settings.max_patch_files}).")
        return result

    diffs: list[str] = []
    for path in sorted(changed):
        updated = changed[path]
        if len(updated.encode("utf-8")) > max_bytes:
            result.errors.append(f"{path}: the result exceeds the file size limit.")
            continue
        file_diff = unified_diff(path, originals[path], updated)
        diffs.append(file_diff)
        body = [line for line in file_diff.splitlines() if not line.startswith(("+++", "---"))]
        result.files.append(
            FileChange(
                path=path,
                change="created" if originals[path] is None else "modified",
                additions=sum(line.startswith("+") for line in body),
                deletions=sum(line.startswith("-") for line in body),
                is_test=is_test_path(path),
            )
        )

    diff = "".join(diffs)
    if len(diff) > settings.max_patch_diff_chars:
        result.errors.append(
            f"The diff is too large (max {settings.max_patch_diff_chars} characters)."
        )
    if result.errors:
        result.files = []
        return result

    if not any(f.is_test for f in result.files):
        result.warnings.append("The patch does not add or change a test.")
    if all(f.is_test for f in result.files):
        result.warnings.append("The patch only changes tests; no source file is modified.")
    changed_tests = [f.path for f in result.files if f.is_test and f.change == "modified"]
    if changed_tests:
        result.warnings.append(
            "The patch modifies existing tests ("
            + ", ".join(changed_tests)
            + "); check that it does not weaken them."
        )

    result.ok = True
    result.diff = diff
    result.diff_sha256 = _sha256(diff)
    result.base_fingerprint = _fingerprint({p: originals[p] for p in changed})
    result.updated = changed
    return result


def apply_patch(
    workspace: Path,
    submission: PatchSubmission,
    *,
    expected_diff_sha256: str,
    expected_fingerprint: str,
) -> PatchValidation:
    """Re-validate, confirm nothing changed, then write all files (all-or-nothing)."""
    validation = validate_patch(workspace, submission)
    if not validation.ok:
        raise StalePatchError("The patch no longer applies: " + "; ".join(validation.errors))
    if (
        validation.base_fingerprint != expected_fingerprint
        or validation.diff_sha256 != expected_diff_sha256
    ):
        raise StalePatchError("The workspace changed since the patch was approved.")

    root = workspace.resolve()
    backups: dict[Path, bytes | None] = {}
    try:
        for path, text in validation.updated.items():
            target = resolve_workspace_path(root, path)
            backups[target] = target.read_bytes() if target.exists() else None
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=".patch-")
            with os.fdopen(fd, "wb") as handle:
                handle.write(text.encode("utf-8"))
            os.replace(tmp_name, target)
    except Exception:
        for target, original in backups.items():
            if original is None:
                target.unlink(missing_ok=True)
            else:
                target.write_bytes(original)
        raise
    return validation
