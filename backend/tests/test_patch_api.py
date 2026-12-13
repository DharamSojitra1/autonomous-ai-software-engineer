import hashlib
import threading
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agent.llm import ScriptedChatModel, tool_call_message
from app.agent.report import REPORT_TOOL_NAME
from app.config import get_settings
from app.main import app
from app.patching.patches import PATCH_TOOL_NAME
from app.services import run_service
from app.services.run_service import run_manager

client = TestClient(app)
API = "/api/v1"
SOURCE = b"def add(a, b):\n    return a - b\n"
PATCH = {
    "summary": "Use + in add().",
    "edits": [
        {"path": "app/main.py", "old_text": "return a - b", "new_text": "return a + b"},
        {
            "path": "tests/test_add.py",
            "old_text": "",
            "new_text": "from app.main import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        },
    ],
}


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch) -> tuple[str, Path]:
    monkeypatch.setattr(get_settings(), "workspace_root", tmp_path)
    workspace_id = str(uuid4())
    root = tmp_path / workspace_id
    (root / "app").mkdir(parents=True)
    (root / "app" / "main.py").write_bytes(SOURCE)
    return workspace_id, root


def script(patch_args=PATCH, extra=()):
    return [
        AIMessage("- read app/main.py"),
        tool_call_message("read_file", {"path": "app/main.py"}),
        tool_call_message(
            REPORT_TOOL_NAME, {"summary": "add() subtracts.", "relevant_files": ["app/main.py"]}
        ),
        *extra,
        tool_call_message(PATCH_TOOL_NAME, patch_args),
    ]


def run_fix(workspace_id, monkeypatch, steps=None) -> dict:
    model = ScriptedChatModel(steps or script())
    monkeypatch.setattr(run_service, "create_chat_model", lambda: model)
    response = client.post(
        f"{API}/runs", json={"workspace_id": workspace_id, "task": "add is wrong", "mode": "fix"}
    )
    assert response.status_code == 202
    assert response.json()["mode"] == "fix"
    return run_manager.wait(response.json()["id"])


def only_patch(run_id: str) -> dict:
    patches = client.get(f"{API}/runs/{run_id}/patches").json()
    assert len(patches) == 1
    return patches[0]


def approve(patch: dict, diff_sha256: str | None = None):
    return client.post(
        f"{API}/patches/{patch['id']}/approval",
        json={
            "decision": "approve",
            "diff_sha256": diff_sha256 or patch["diff_sha256"],
            "comment": "LGTM",
        },
    )


def test_fix_run_proposes_patch_without_touching_workspace(workspace, monkeypatch):
    workspace_id, root = workspace

    run = run_fix(workspace_id, monkeypatch)

    assert run["status"] == "completed"
    assert run["stats"]["patch_status"] == "validated"
    patch = only_patch(run["id"])
    assert patch["status"] == "validated"
    assert [f["path"] for f in patch["validation"]["files"]] == ["app/main.py", "tests/test_add.py"]
    assert (root / "app" / "main.py").read_bytes() == SOURCE
    assert not (root / "tests").exists()

    diff = client.get(f"{API}/patches/{patch['id']}/diff").json()
    assert "+    return a + b" in diff["diff"]
    assert diff["diff_sha256"] == hashlib.sha256(diff["diff"].encode()).hexdigest()

    events = [e["type"] for e in client.get(f"{API}/runs/{run['id']}/events").json()["events"]]
    assert {"propose_started", "patch_validated", "patch_proposed"} <= set(events)


def test_investigate_mode_makes_no_patch(workspace, monkeypatch):
    workspace_id, _ = workspace
    model = ScriptedChatModel(script()[:3])
    monkeypatch.setattr(run_service, "create_chat_model", lambda: model)
    run_id = client.post(f"{API}/runs", json={"workspace_id": workspace_id, "task": "x"}).json()[
        "id"
    ]

    assert run_manager.wait(run_id)["status"] == "completed"
    assert client.get(f"{API}/runs/{run_id}/patches").json() == []


def test_approve_then_apply(workspace, monkeypatch):
    workspace_id, root = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])

    approved = approve(patch)
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    assert (root / "app" / "main.py").read_bytes() == SOURCE  # approval alone writes nothing

    applied = client.post(f"{API}/patches/{patch['id']}/apply")
    assert applied.status_code == 200 and applied.json()["status"] == "applied"
    assert b"return a + b" in (root / "app" / "main.py").read_bytes()
    assert (root / "tests" / "test_add.py").is_file()

    audit = client.get(f"{API}/patches/{patch['id']}/audit").json()
    assert [(a["action"], a["result"]) for a in audit] == [
        ("approval", "approved"),
        ("apply", "applied"),
    ]
    assert audit[0]["actor"] == "local-user" and audit[0]["comment"] == "LGTM"

    again = client.post(f"{API}/patches/{patch['id']}/apply")
    assert again.status_code == 409


def test_apply_requires_approval(workspace, monkeypatch):
    workspace_id, root = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])

    response = client.post(f"{API}/patches/{patch['id']}/apply")

    assert response.status_code == 409
    assert (root / "app" / "main.py").read_bytes() == SOURCE
    audit = client.get(f"{API}/patches/{patch['id']}/audit").json()
    assert audit[-1]["action"] == "apply" and audit[-1]["result"] == "refused"


def test_approval_needs_matching_hash(workspace, monkeypatch):
    workspace_id, _ = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])

    response = approve(patch, diff_sha256="f" * 64)

    assert response.status_code == 409
    assert "does not match" in response.json()["detail"]
    assert client.get(f"{API}/patches/{patch['id']}").json()["status"] == "validated"


def test_reject_blocks_apply(workspace, monkeypatch):
    workspace_id, root = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])

    rejected = client.post(
        f"{API}/patches/{patch['id']}/approval",
        json={"decision": "reject", "diff_sha256": patch["diff_sha256"], "comment": "No."},
    )

    assert rejected.json()["status"] == "rejected"
    assert client.post(f"{API}/patches/{patch['id']}/apply").status_code == 409
    assert approve(patch).status_code == 409  # cannot re-approve a rejected patch
    assert (root / "app" / "main.py").read_bytes() == SOURCE


def test_workspace_change_makes_patch_stale(workspace, monkeypatch):
    workspace_id, root = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])
    approve(patch)
    (root / "app" / "main.py").write_bytes(SOURCE + b"# changed by someone else\n")

    response = client.post(f"{API}/patches/{patch['id']}/apply")

    assert response.status_code == 409
    assert client.get(f"{API}/patches/{patch['id']}").json()["status"] == "stale"
    assert b"changed by someone else" in (root / "app" / "main.py").read_bytes()


def test_revalidate_detects_change_before_approval(workspace, monkeypatch):
    workspace_id, root = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])
    assert client.post(f"{API}/patches/{patch['id']}/validate").json()["status"] == "validated"

    (root / "app" / "main.py").write_bytes(b"def add(a, b):\n    return a - b  # edited\n")

    stale = client.post(f"{API}/patches/{patch['id']}/validate").json()
    assert stale["status"] == "stale"
    assert approve(patch).status_code == 409


def test_invalid_patch_is_repaired_then_recorded(workspace, monkeypatch):
    workspace_id, _ = workspace
    bad = {"summary": "x", "edits": [{"path": "app/main.py", "old_text": "nope", "new_text": "y"}]}
    steps = script(extra=[tool_call_message(PATCH_TOOL_NAME, bad)])

    run = run_fix(workspace_id, monkeypatch, steps)

    assert only_patch(run["id"])["status"] == "validated"
    events = client.get(f"{API}/runs/{run['id']}/events").json()["events"]
    results = [e["data"]["ok"] for e in events if e["type"] == "patch_validated"]
    assert results == [False, True]


def test_attempt_limit_records_invalid_patch(workspace, monkeypatch):
    workspace_id, root = workspace
    monkeypatch.setattr(get_settings(), "agent_max_patch_attempts", 2)
    bad = {"summary": "x", "edits": [{"path": "../evil.py", "old_text": "", "new_text": "y"}]}
    steps = script(patch_args=bad, extra=[tool_call_message(PATCH_TOOL_NAME, bad)])

    run = run_fix(workspace_id, monkeypatch, steps)

    patch = only_patch(run["id"])
    assert patch["status"] == "invalid"
    assert "Invalid repository path" in patch["validation"]["errors"][0]
    assert approve({**patch, "diff_sha256": "a" * 64}).status_code == 409
    assert not (root.parent / "evil.py").exists()


def test_patch_limit_without_submission(workspace, monkeypatch):
    workspace_id, _ = workspace
    monkeypatch.setattr(get_settings(), "agent_max_patch_iterations", 2)
    steps = [*script()[:3], AIMessage("thinking"), AIMessage("still thinking")]

    run = run_fix(workspace_id, monkeypatch, steps)

    assert run["status"] == "completed"
    assert run["report"]["summary"] == "add() subtracts."
    assert client.get(f"{API}/runs/{run['id']}/patches").json() == []
    events = [e["type"] for e in client.get(f"{API}/runs/{run['id']}/events").json()["events"]]
    assert "patch_not_produced" in events


def test_cannot_apply_during_active_run(workspace, monkeypatch):
    workspace_id, root = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])
    approve(patch)

    entered, proceed = threading.Event(), threading.Event()

    def slow_plan(_messages):
        entered.set()
        proceed.wait(5)
        return AIMessage("plan")

    model = ScriptedChatModel([slow_plan, tool_call_message(REPORT_TOOL_NAME, {"summary": "x"})])
    monkeypatch.setattr(run_service, "create_chat_model", lambda: model)
    run_id = client.post(f"{API}/runs", json={"workspace_id": workspace_id, "task": "x"}).json()[
        "id"
    ]
    assert entered.wait(5)

    response = client.post(f"{API}/patches/{patch['id']}/apply")
    proceed.set()
    run_manager.wait(run_id)

    assert response.status_code == 409
    assert (root / "app" / "main.py").read_bytes() == SOURCE
    assert client.post(f"{API}/patches/{patch['id']}/apply").status_code == 200


def test_diff_display_redacts_secrets(workspace, monkeypatch):
    workspace_id, root = workspace
    key = "AKIA" + "ABCDEFGHIJKLMNOP"
    (root / "app" / "main.py").write_bytes(SOURCE + f"KEY = '{key}'\n".encode())
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])

    diff = client.get(f"{API}/patches/{patch['id']}/diff").json()

    assert key not in diff["diff"]
    assert diff["redactions"] >= 1


def test_unknown_patch_and_bad_requests(workspace, monkeypatch):
    missing = str(uuid4())
    for method, url in [
        ("get", f"{API}/patches/{missing}"),
        ("get", f"{API}/patches/{missing}/diff"),
        ("get", f"{API}/patches/{missing}/audit"),
        ("post", f"{API}/patches/{missing}/validate"),
        ("post", f"{API}/patches/{missing}/apply"),
        ("get", f"{API}/runs/{missing}/patches"),
    ]:
        assert getattr(client, method)(url).status_code == 404

    workspace_id, _ = workspace
    patch = only_patch(run_fix(workspace_id, monkeypatch)["id"])
    url = f"{API}/patches/{patch['id']}/approval"
    assert client.post(url, json={"decision": "maybe", "diff_sha256": "a" * 64}).status_code == 422
    assert client.post(url, json={"decision": "approve", "diff_sha256": "short"}).status_code == 422
    assert (
        client.post(
            f"{API}/runs", json={"workspace_id": workspace_id, "task": "x", "mode": "yolo"}
        ).status_code
        == 422
    )
