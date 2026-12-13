"""Patch download (.patch file) and compatibility with `git apply`."""

import hashlib
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_patch_api import (  # noqa: F401
    API,
    PATCH_TOOL_NAME,
    SOURCE,
    approve,
    only_patch,
    run_fix,
    script,
    workspace,
)

from app.main import app
from app.patching.patches import PatchSubmission, validate_patch

client = TestClient(app)
GIT = shutil.which("git")
needs_git = pytest.mark.skipif(GIT is None, reason="git is not installed.")


def git_apply(directory: Path, patch_text: str) -> subprocess.CompletedProcess:
    patch_file = directory.parent / f"{directory.name}.patch"
    patch_file.write_bytes(patch_text.encode("utf-8"))
    # Our own generated diff applied to our own temp files: no repository code runs.
    return subprocess.run(
        # autocrlf off: test the diff itself, not this machine's line-ending conversion.
        [GIT, "-c", "core.autocrlf=false", "apply", "--verbose", str(patch_file)],
        cwd=directory,
        capture_output=True,
        text=True,
        check=False,
    )


def test_download_is_the_exact_raw_diff(workspace, monkeypatch):  # noqa: F811
    workspace_id, _ = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])

    response = client.get(f"{API}/patches/{patch['id']}/download")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/x-diff")
    assert (
        response.headers["content-disposition"]
        == f'attachment; filename="patch-{patch["id"][:8]}.patch"'
    )
    assert response.headers["x-diff-sha256"] == patch["diff_sha256"]
    assert response.headers["cache-control"] == "no-store"
    assert hashlib.sha256(response.content).hexdigest() == patch["diff_sha256"]

    audit = client.get(f"{API}/patches/{patch['id']}/audit").json()
    assert (audit[-1]["action"], audit[-1]["result"]) == ("download", "downloaded")


def test_download_is_not_redacted_unlike_the_view(workspace, monkeypatch):  # noqa: F811
    workspace_id, root = workspace
    key = "AKIA" + "ABCDEFGHIJKLMNOP"
    (root / "app" / "main.py").write_bytes(f"KEY = '{key}'\n".encode() + SOURCE)
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])

    view = client.get(f"{API}/patches/{patch['id']}/diff").json()["diff"]
    download = client.get(f"{API}/patches/{patch['id']}/download").text

    assert key not in view
    assert key in download  # must match the real code to apply


def test_download_allowed_after_approval_and_apply(workspace, monkeypatch):  # noqa: F811
    workspace_id, _ = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])
    approve(patch)
    assert client.get(f"{API}/patches/{patch['id']}/download").status_code == 200
    client.post(f"{API}/patches/{patch['id']}/apply")
    assert client.get(f"{API}/patches/{patch['id']}/download").status_code == 200


def test_download_refused_for_rejected_invalid_and_unknown(workspace, monkeypatch):  # noqa: F811
    workspace_id, _ = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])
    client.post(
        f"{API}/patches/{patch['id']}/approval",
        json={"decision": "reject", "diff_sha256": patch["diff_sha256"]},
    )

    rejected = client.get(f"{API}/patches/{patch['id']}/download")
    assert rejected.status_code == 409
    audit = client.get(f"{API}/patches/{patch['id']}/audit").json()
    assert (audit[-1]["action"], audit[-1]["result"]) == ("download", "refused")

    bad = {"summary": "x", "edits": [{"path": "../evil.py", "old_text": "", "new_text": "y"}]}
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "agent_max_patch_attempts", 1)
    invalid = only_patch(run_fix(workspace_id, monkeypatch, script(patch_args=bad))["id"])
    assert invalid["status"] == "invalid"
    assert client.get(f"{API}/patches/{invalid['id']}/download").status_code == 409
    assert client.get(f"{API}/patches/{uuid4()}/download").status_code == 404


@needs_git
@pytest.mark.parametrize(
    ("files", "edits"),
    [
        pytest.param(
            {"app/main.py": b"def add(a, b):\n    return a - b\n"},
            [("app/main.py", "return a - b", "return a + b")],
            id="modify",
        ),
        pytest.param(
            {"app/main.py": b"x = 1\n"},
            [("tests/unit/test_new.py", "", "def test_new():\n    assert True\n")],
            id="create-nested",
        ),
        pytest.param(
            {"w.py": b"def f():\r\n    return 1\r\n"},
            [("w.py", "def f():\n    return 1", "def f():\n    return 2")],
            id="crlf",
        ),
        pytest.param(
            {"n.py": b"a = 1\nb = 2"},
            [("n.py", "b = 2", "b = 3")],
            id="no-trailing-newline",
        ),
        pytest.param(
            {"m.py": b"one\ntwo\nthree\n" + b"filler\n" * 30 + b"last = 0\n"},
            [("m.py", "two", "TWO"), ("m.py", "last = 0", "last = 1")],
            id="two-hunks",
        ),
    ],
)
def test_git_apply_accepts_generated_diffs(tmp_path, files, edits):
    original, target = tmp_path / "original", tmp_path / "target"
    for root in (original, target):
        for path, content in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes(content)

    submission = PatchSubmission.model_validate(
        {"summary": "s", "edits": [{"path": p, "old_text": o, "new_text": n} for p, o, n in edits]}
    )
    validation = validate_patch(original, submission)
    assert validation.ok, validation.errors

    result = git_apply(target, validation.diff)

    assert result.returncode == 0, result.stderr
    for path, expected in validation.updated.items():
        assert (target / path).read_bytes() == expected.encode("utf-8"), path
