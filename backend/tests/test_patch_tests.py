"""Before/after sandbox test runs for proposed patches (Phase 4 wiring).

The sandbox itself is replaced by a fake here; real containers are covered by the
Docker-marked tests in test_sandbox.py.
"""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_patch_api import API, SOURCE, approve, only_patch, run_fix, workspace  # noqa: F401

from app.config import get_settings
from app.main import app
from app.sandbox import runner as sandbox_runner
from app.sandbox.parsers import TestCounts, TestResult
from app.sandbox.runner import SandboxRun
from app.services import patch_test_service

client = TestClient(app)


class FakeSandbox:
    def __init__(self, before="failed", after="passed"):
        self.outcomes = {"before": before, "after": after}
        self.calls: list[dict | None] = []

    def __call__(self, _workspace, command, *, overrides=None, settings=None):
        self.calls.append(overrides)
        phase = "after" if overrides else "before"
        outcome = self.outcomes[phase]
        counts = TestCounts(
            total=1, passed=int(outcome == "passed"), failed=int(outcome == "failed")
        )
        return SandboxRun(
            ran=True,
            result=TestResult(outcome, 0 if outcome == "passed" else 1, counts),
            output=f"{phase} output",
            seconds=0.1,
            command=list(command.argv),
        )


@pytest.fixture
def sandbox(monkeypatch) -> FakeSandbox:
    fake = FakeSandbox()
    monkeypatch.setattr(sandbox_runner, "run_tests", fake)
    return fake


def test_fix_run_tests_patch_before_and_after(workspace, sandbox, monkeypatch):  # noqa: F811
    workspace_id, root = workspace
    monkeypatch.setattr(get_settings(), "sandbox_run_patch_tests", True)

    run = run_fix(workspace_id, monkeypatch)

    assert run["status"] == "completed"
    assert run["stats"]["tests"] == {"before": "failed", "after": "passed"}
    # "before" runs the workspace as is; "after" gets the patched files as overrides.
    assert sandbox.calls[0] is None
    assert "return a + b" in sandbox.calls[1]["app/main.py"]
    assert "tests/test_add.py" in sandbox.calls[1]
    assert (root / "app" / "main.py").read_bytes() == SOURCE  # workspace untouched

    patch = only_patch(run["id"])
    runs = client.get(f"{API}/patches/{patch['id']}/tests").json()
    assert [(r["phase"], r["outcome"], r["ran"]) for r in runs] == [
        ("before", "failed", True),
        ("after", "passed", True),
    ]
    assert runs[1]["diff_sha256"] == patch["diff_sha256"]
    events = [e["type"] for e in client.get(f"{API}/runs/{run['id']}/events").json()["events"]]
    assert (
        events.index("tests_started")
        < events.index("tests_finished")
        < events.index("run_finished")
    )


def test_tests_can_be_rerun_on_demand(workspace, sandbox, monkeypatch):  # noqa: F811
    workspace_id, _ = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])
    assert client.get(f"{API}/patches/{patch['id']}/tests").json() == []

    response = client.post(f"{API}/patches/{patch['id']}/tests")

    assert response.status_code == 200
    assert [r["phase"] for r in response.json()] == ["before", "after"]
    approve(patch)
    assert (
        client.post(f"{API}/patches/{patch['id']}/tests").status_code == 200
    )  # approved is testable too
    assert len(client.get(f"{API}/patches/{patch['id']}/tests").json()) == 4


def test_without_docker_tests_are_recorded_as_not_run(workspace, monkeypatch):  # noqa: F811
    workspace_id, _ = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])
    monkeypatch.setattr(sandbox_runner.shutil, "which", lambda _name: None)

    def no_popen(*_args, **_kwargs):
        raise AssertionError("nothing may run on the host")

    monkeypatch.setattr(sandbox_runner.subprocess, "Popen", no_popen)

    runs = client.post(f"{API}/patches/{patch['id']}/tests").json()

    assert [(r["ran"], r["outcome"]) for r in runs] == [(False, None), (False, None)]
    assert all("Docker is not installed" in r["reason"] for r in runs)


def test_refused_for_rejected_stale_or_unknown_patches(workspace, sandbox, monkeypatch):  # noqa: F811
    workspace_id, root = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])
    (root / "app" / "main.py").write_bytes(SOURCE + b"# edited\n")

    stale = client.post(f"{API}/patches/{patch['id']}/tests")
    assert stale.status_code == 409 and "changed" in stale.json()["detail"]

    (root / "app" / "main.py").write_bytes(SOURCE)
    client.post(
        f"{API}/patches/{patch['id']}/approval",
        json={"decision": "reject", "diff_sha256": patch["diff_sha256"]},
    )
    assert client.post(f"{API}/patches/{patch['id']}/tests").status_code == 409
    assert client.post(f"{API}/patches/{uuid4()}/tests").status_code == 404
    assert client.get(f"{API}/patches/{uuid4()}/tests").status_code == 404
    assert sandbox.calls == []


def test_only_one_sandbox_run_at_a_time(workspace, sandbox, monkeypatch):  # noqa: F811
    workspace_id, _ = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])

    assert patch_test_service._test_lock.acquire(blocking=False)
    try:
        response = client.post(f"{API}/patches/{patch['id']}/tests")
    finally:
        patch_test_service._test_lock.release()

    assert response.status_code == 409 and "in progress" in response.json()["detail"]


def test_sandbox_failure_does_not_fail_the_run(workspace, monkeypatch):  # noqa: F811
    workspace_id, _ = workspace
    monkeypatch.setattr(get_settings(), "sandbox_run_patch_tests", True)

    def broken(*_args, **_kwargs):
        raise RuntimeError("docker exploded")

    monkeypatch.setattr(sandbox_runner, "run_tests", broken)

    run = run_fix(workspace_id, monkeypatch)

    assert run["status"] == "completed"
    assert "tests" not in run["stats"]
    events = client.get(f"{API}/runs/{run['id']}/events").json()["events"]
    finished = [e for e in events if e["type"] == "tests_finished"]
    assert finished and "docker exploded" in finished[0]["data"]["error"]
    # The lock was released, so the next attempt can run.
    assert patch_test_service._test_lock.acquire(blocking=False)
    patch_test_service._test_lock.release()
