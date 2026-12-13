import base64
import json
import logging
from pathlib import Path
from urllib.parse import unquote
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from pydantic import SecretStr

from app.agent.llm import ScriptedChatModel, tool_call_message
from app.agent.report import REPORT_TOOL_NAME
from app.config import get_settings
from app.db import database
from app.main import app
from app.patching.patches import PATCH_TOOL_NAME
from app.services import github_service, run_service
from app.services.github_service import GitHubClient, GitHubError
from app.services.run_service import run_manager

client = TestClient(app)
API = "/api/v1"
TOKEN = "github_pat_TESTTOKEN_do_not_leak_0123456789"
SOURCE = "def add(a, b):\n    return a - b\n"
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
TARGET = {"owner": "octo", "repo": "demo", "base_branch": "main"}


class FakeGitHub:
    """A stateful stand-in for the few GitHub endpoints the app uses. Records every request."""

    def __init__(self) -> None:
        self.files = {"app/main.py": SOURCE}
        self.branches = {"main": "base-sha-0001"}
        self.permissions = {"push": True}
        self.archived = False
        self.fail_put = False
        self.fail_delete = False
        self.requests: list[tuple[str, str]] = []
        self.auth_headers: set[str] = set()
        self.pr_calls: list[dict] = []
        self.put_calls: list[dict] = []

    def _blob_sha(self, text: str) -> str:
        return "blob-" + str(abs(hash(text)) % 10_000)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path)
        self.requests.append((request.method, path))
        self.auth_headers.add(request.headers.get("authorization", ""))
        base = "/repos/octo/demo"
        if not path.startswith(base):
            return httpx.Response(404, json={"message": "Not Found"})
        rest = path[len(base) :]
        if request.method == "GET" and rest == "":
            return httpx.Response(
                200, json={"archived": self.archived, "permissions": self.permissions}
            )
        if request.method == "GET" and rest.startswith("/branches/"):
            name = rest[len("/branches/") :]
            if name not in self.branches:
                return httpx.Response(404, json={"message": "Branch not found"})
            return httpx.Response(200, json={"name": name, "commit": {"sha": self.branches[name]}})
        if request.method == "GET" and rest.startswith("/contents/"):
            name = rest[len("/contents/") :]
            if name not in self.files:
                return httpx.Response(404, json={"message": "Not Found"})
            text = self.files[name]
            return httpx.Response(
                200,
                json={
                    "type": "file",
                    "encoding": "base64",
                    "sha": self._blob_sha(text),
                    "content": base64.encodebytes(text.encode()).decode(),
                },
            )
        if request.method == "POST" and rest == "/git/refs":
            body = json.loads(request.content)
            self.branches[body["ref"].removeprefix("refs/heads/")] = body["sha"]
            return httpx.Response(201, json={"ref": body["ref"]})
        if request.method == "PUT" and rest.startswith("/contents/"):
            body = json.loads(request.content)
            self.put_calls.append({"path": rest[len("/contents/") :], **body})
            if self.fail_put:
                return httpx.Response(422, json={"message": "Invalid request"})
            return httpx.Response(200, json={"content": {}})
        if request.method == "POST" and rest == "/pulls":
            body = json.loads(request.content)
            self.pr_calls.append(body)
            return httpx.Response(
                201,
                json={
                    "number": 7,
                    "html_url": "https://github.com/octo/demo/pull/7",
                    "draft": body["draft"],
                },
            )
        if request.method == "DELETE" and rest.startswith("/git/refs/heads/"):
            if self.fail_delete:
                return httpx.Response(500, json={"message": "boom"})
            self.branches.pop(rest[len("/git/refs/heads/") :], None)
            return httpx.Response(204)
        return httpx.Response(404, json={"message": "Not Found"})

    def methods(self) -> list[str]:
        return [m for m, _ in self.requests]


@pytest.fixture
def gh(monkeypatch) -> FakeGitHub:
    fake = FakeGitHub()
    monkeypatch.setattr(get_settings(), "github_token", SecretStr(TOKEN))
    monkeypatch.setattr(
        github_service,
        "client_factory",
        lambda: GitHubClient(
            TOKEN, "https://api.github.com", transport=httpx.MockTransport(fake.handle)
        ),
    )
    return fake


@pytest.fixture
def patch_id(tmp_path: Path, monkeypatch) -> str:
    """An approved patch whose base files match FakeGitHub's repository."""
    monkeypatch.setattr(get_settings(), "workspace_root", tmp_path)
    workspace_id = str(uuid4())
    (tmp_path / workspace_id / "app").mkdir(parents=True)
    (tmp_path / workspace_id / "app" / "main.py").write_bytes(SOURCE.encode())
    model = ScriptedChatModel(
        [
            AIMessage("plan"),
            tool_call_message(
                REPORT_TOOL_NAME, {"summary": "add subtracts", "relevant_files": ["app/main.py"]}
            ),
            tool_call_message(PATCH_TOOL_NAME, PATCH),
        ]
    )
    monkeypatch.setattr(run_service, "create_chat_model", lambda: model)
    run = client.post(
        f"{API}/runs", json={"workspace_id": workspace_id, "task": "x", "mode": "fix"}
    ).json()
    run_manager.wait(run["id"])
    patch = client.get(f"{API}/runs/{run['id']}/patches").json()[0]
    approve(patch)
    return patch["id"]


def approve(patch: dict) -> None:
    response = client.post(
        f"{API}/patches/{patch['id']}/approval",
        json={"decision": "approve", "diff_sha256": patch["diff_sha256"]},
    )
    assert response.status_code == 200


def diff_hash(pid: str) -> str:
    return client.get(f"{API}/patches/{pid}/diff").json()["diff_sha256"]


def create(pid: str, **overrides):
    body = {
        **TARGET,
        "confirm_repo": "octo/demo",
        "confirm_diff_sha256": diff_hash(pid),
        **overrides,
    }
    return client.post(f"{API}/patches/{pid}/pull-request", json=body)


def audit(pid: str) -> list[tuple[str, str]]:
    return [(a["action"], a["result"]) for a in client.get(f"{API}/patches/{pid}/audit").json()]


# --- Configuration -----------------------------------------------------------------


def test_status_reports_configuration_without_secrets(monkeypatch):
    assert client.get(f"{API}/github/status").json() == {"configured": False}
    monkeypatch.setattr(get_settings(), "github_token", SecretStr(TOKEN))

    response = client.get(f"{API}/github/status")

    assert response.json() == {"configured": True}
    assert TOKEN not in response.text


def test_not_configured_is_a_clear_conflict(patch_id):
    response = client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET)

    assert response.status_code == 409 and "not configured" in response.json()["detail"]


def test_api_url_must_be_https():
    with pytest.raises(GitHubError):
        GitHubClient(TOKEN, "http://api.github.com")


# --- Preview (read-only) -----------------------------------------------------------


def test_preview_is_read_only_and_matches_the_approved_diff(gh, patch_id):
    response = client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET)

    assert response.status_code == 200
    plan = response.json()
    assert plan["errors"] == []
    assert plan["ok"] is True and plan["diff_matches"] is True
    assert plan["draft"] is True
    assert plan["branch"].startswith("ai-swe/patch-")
    assert [f["path"] for f in plan["files"]] == ["app/main.py", "tests/test_add.py"]
    assert plan["title"] == "Fix: Use + in add()."
    assert "will not merge itself" in plan["body"] and "local-user" in plan["body"]
    assert set(gh.methods()) == {"GET"}, "a preview must never write to GitHub"
    assert gh.auth_headers == {f"Bearer {TOKEN}"}
    assert TOKEN not in response.text


def test_preview_body_reports_test_results_honestly(gh, patch_id):
    pid_diff = diff_hash(patch_id)
    database.insert_patch_test_run(
        patch_id,
        phase="before",
        diff_sha256=pid_diff,
        run={
            "ran": True,
            "result": {"outcome": "failed", "counts": {"passed": 0, "failed": 1, "errors": 0}},
        },
    )
    database.insert_patch_test_run(
        patch_id,
        phase="after",
        diff_sha256=pid_diff,
        run={"ran": False, "reason": "Docker is not installed"},
    )

    body = client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET).json()["body"]

    assert "Before the patch: **failed** (0 passed, 1 failed" in body
    assert "With the patch: not run (Docker is not installed)" in body
    assert "evidence, not proof" in body


def test_preview_says_tests_not_run_when_there_are_none(gh, patch_id):
    body = client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET).json()["body"]

    assert "**not run**" in body


def test_only_approved_or_applied_patches_can_be_previewed(gh, patch_id):
    database.update_patch(patch_id, status="validated")
    assert (
        client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET).status_code
        == 409
    )
    database.update_patch(patch_id, status="rejected")
    assert (
        client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET).status_code
        == 409
    )
    database.update_patch(patch_id, status="applied")
    assert (
        client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET).status_code
        == 200
    )


def test_base_branch_that_no_longer_has_the_text_is_refused(gh, patch_id):
    gh.files["app/main.py"] = "def add(a, b):\n    return a * b\n"

    plan = client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET).json()

    assert plan["ok"] is False and plan["diff_matches"] is False
    assert "no longer applies" in plan["errors"][0]


def test_base_branch_with_other_differences_gives_a_different_diff_and_is_refused(gh, patch_id):
    gh.files["app/main.py"] = (
        "# header added upstream\n" + SOURCE
    )  # edit still applies, diff differs

    plan = client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET).json()

    assert plan["ok"] is False and plan["diff_matches"] is False
    assert "would not be the diff you approved" in plan["errors"][0]


def test_missing_push_permission_archived_repo_and_existing_branch_are_reported(gh, patch_id):
    gh.permissions = {"push": False}
    gh.archived = True
    first = client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET).json()
    assert first["ok"] is False
    assert any("archived" in e for e in first["errors"]) and any(
        "cannot push" in e for e in first["errors"]
    )

    gh.permissions, gh.archived = {"push": True}, False
    gh.branches[first["branch"]] = "x"
    second = client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET).json()
    assert any("already exists" in e for e in second["errors"])


def test_unknown_base_branch_is_404(gh, patch_id):
    response = client.post(
        f"{API}/patches/{patch_id}/pull-request/preview", json={**TARGET, "base_branch": "nope"}
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "target",
    [
        {"owner": "-bad", "repo": "demo", "base_branch": "main"},
        {"owner": "octo", "repo": "..", "base_branch": "main"},
        {"owner": "octo", "repo": "de mo", "base_branch": "main"},
        {"owner": "octo", "repo": "demo", "base_branch": "../main"},
        {"owner": "octo", "repo": "demo", "base_branch": "-main"},
        {"owner": "octo", "repo": "demo", "base_branch": "a b"},
        {"owner": "octo", "repo": "demo", "base_branch": "x?y=1"},
    ],
)
def test_unsafe_repository_identifiers_never_reach_github(gh, patch_id, target):
    response = client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=target)

    assert response.status_code == 422
    assert gh.requests == []


# --- Creating the pull request -----------------------------------------------------


def test_create_makes_a_branch_commits_and_opens_a_draft_never_merging(gh, patch_id):
    response = create(patch_id)

    assert response.status_code == 201
    record = response.json()
    assert record["number"] == 7 and record["draft"] is True
    assert record["url"] == "https://github.com/octo/demo/pull/7"
    assert record["branch"].startswith("ai-swe/patch-")
    # Exactly: reads, then one branch, one write per file to THAT branch, one pull request.
    writes = [(m, p) for m, p in gh.requests if m != "GET"]
    assert [m for m, _ in writes] == ["POST", "PUT", "PUT", "POST"]
    assert gh.put_calls[0]["branch"] == record["branch"] != "main"
    assert {c["path"] for c in gh.put_calls} == {"app/main.py", "tests/test_add.py"}
    assert all(c["branch"] == record["branch"] for c in gh.put_calls)
    assert gh.pr_calls[0]["draft"] is True and gh.pr_calls[0]["base"] == "main"
    assert not any("merge" in p for _, p in gh.requests)
    assert not any(m in ("PATCH", "DELETE") for m, _ in gh.requests)
    assert base64.b64decode(
        next(c for c in gh.put_calls if c["path"] == "app/main.py")["content"]
    ) == (b"def add(a, b):\n    return a + b\n")
    existing = next(c for c in gh.put_calls if c["path"] == "app/main.py")
    assert existing["sha"] and "sha" not in next(
        c for c in gh.put_calls if c["path"] == "tests/test_add.py"
    )
    assert audit(patch_id)[-1] == ("pull_request", "created")
    assert client.get(f"{API}/patches/{patch_id}/pull-requests").json()[0]["number"] == 7
    assert TOKEN not in response.text


def test_create_needs_the_typed_repository_name(gh, patch_id):
    response = create(patch_id, confirm_repo="octo/other")

    assert response.status_code == 409 and "owner/repo" in response.json()["detail"]
    assert gh.requests == []
    assert audit(patch_id)[-1] == ("pull_request", "refused")


def test_create_needs_the_approved_diff_hash(gh, patch_id):
    response = create(patch_id, confirm_diff_sha256="0" * 64)

    assert response.status_code == 409 and "hash" in response.json()["detail"]
    assert gh.requests == []


def test_create_is_refused_when_the_base_changed(gh, patch_id):
    gh.files["app/main.py"] = "# upstream\n" + SOURCE

    response = create(patch_id)

    assert response.status_code == 409
    assert [m for m in gh.methods() if m != "GET"] == [], (
        "nothing may be written when the diff differs"
    )


def test_a_second_pull_request_for_the_same_patch_is_refused(gh, patch_id):
    assert create(patch_id).status_code == 201
    writes_before = len([m for m in gh.methods() if m != "GET"])

    again = create(patch_id)

    assert again.status_code == 409 and "already exists" in again.json()["detail"]
    assert len([m for m in gh.methods() if m != "GET"]) == writes_before


def test_a_failure_midway_deletes_only_the_new_branch(gh, patch_id):
    gh.fail_put = True

    response = create(patch_id)

    assert response.status_code == 400
    assert "was deleted" in response.json()["detail"]
    assert list(gh.branches) == ["main"], "the partial branch is removed and main is untouched"
    deletes = [p for m, p in gh.requests if m == "DELETE"]
    assert len(deletes) == 1 and "/git/refs/heads/ai-swe/" in deletes[0]
    assert gh.pr_calls == []
    assert audit(patch_id)[-1] == ("pull_request", "failed")
    assert client.get(f"{API}/patches/{patch_id}/pull-requests").json() == []


def test_if_cleanup_fails_the_user_is_told_to_remove_the_branch(gh, patch_id):
    gh.fail_put = True
    gh.fail_delete = True

    detail = create(patch_id).json()["detail"]

    assert "could not be deleted" in detail and "ai-swe/" in detail


def test_cleanup_refuses_branches_outside_the_prefix():
    http = GitHubClient(
        TOKEN,
        "https://api.github.com",
        transport=httpx.MockTransport(lambda r: httpx.Response(204)),
    )

    with pytest.raises(GitHubError, match="did not create"):
        http.delete_own_branch("octo", "demo", "main")


def test_github_errors_never_leak_the_token(gh, patch_id, caplog):
    caplog.set_level(logging.DEBUG)
    github_service.client_factory = lambda: GitHubClient(
        TOKEN,
        "https://api.github.com",
        transport=httpx.MockTransport(
            lambda r: httpx.Response(401, json={"message": f"Bad credentials {TOKEN}"})
        ),
    )

    response = client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET)

    assert response.status_code == 400 and "token was rejected" in response.json()["detail"]
    assert TOKEN not in response.text and TOKEN not in caplog.text


# --- Identity and access ----------------------------------------------------------


def test_requires_authentication_when_enabled_and_records_the_actor(gh, patch_id, monkeypatch):
    key = "k" * 24
    monkeypatch.setattr(get_settings(), "auth_api_keys", SecretStr(f"bob:{key}"))

    assert (
        client.post(f"{API}/patches/{patch_id}/pull-request/preview", json=TARGET).status_code
        == 401
    )
    assert client.get(f"{API}/github/status").status_code == 401

    body = {
        **TARGET,
        "confirm_repo": "octo/demo",
        "confirm_diff_sha256": diff_hash_auth(patch_id, key),
    }
    response = client.post(
        f"{API}/patches/{patch_id}/pull-request",
        json=body,
        headers={"Authorization": f"Bearer {key}"},
    )

    assert response.status_code == 201 and response.json()["actor"] == "bob"
    assert "approved by **bob**" in gh.pr_calls[0]["body"]
    entries = client.get(
        f"{API}/patches/{patch_id}/audit", headers={"Authorization": f"Bearer {key}"}
    ).json()
    assert entries[-1]["action"] == "pull_request" and entries[-1]["actor"] == "bob"


def diff_hash_auth(pid: str, key: str) -> str:
    return client.get(
        f"{API}/patches/{pid}/diff", headers={"Authorization": f"Bearer {key}"}
    ).json()["diff_sha256"]
