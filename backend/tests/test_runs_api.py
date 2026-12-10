import threading
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agent.llm import LLMNotConfiguredError, ScriptedChatModel, tool_call_message
from app.agent.report import REPORT_TOOL_NAME
from app.config import get_settings
from app.db import database
from app.main import app
from app.services import run_service
from app.services.run_service import run_manager

client = TestClient(app)


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch) -> str:
    monkeypatch.setattr(get_settings(), "workspace_root", tmp_path)
    workspace_id = str(uuid4())
    (tmp_path / workspace_id / "app").mkdir(parents=True)
    (tmp_path / workspace_id / "app" / "main.py").write_bytes(b"def add(a, b):\n    return a - b\n")
    return workspace_id


def use_model(monkeypatch, model):
    monkeypatch.setattr(run_service, "create_chat_model", lambda: model)


def good_script():
    return [
        AIMessage("- read app/main.py"),
        tool_call_message("read_file", {"path": "app/main.py"}),
        tool_call_message(
            REPORT_TOOL_NAME,
            {
                "summary": "add() subtracts.",
                "findings": [
                    {
                        "title": "Wrong operator",
                        "explanation": "Uses - instead of +.",
                        "path": "app/main.py",
                        "start_line": 2,
                        "status": "verified",
                    }
                ],
                "relevant_files": ["app/main.py"],
            },
        ),
    ]


def start(workspace_id, task="add() returns the wrong result"):
    return client.post("/api/v1/runs", json={"workspace_id": workspace_id, "task": task})


def test_run_completes_and_is_persisted(workspace, monkeypatch):
    use_model(monkeypatch, ScriptedChatModel(good_script()))

    response = start(workspace)
    assert response.status_code == 202
    run_id = response.json()["id"]
    assert response.json()["status"] in {"queued", "running"}

    run_manager.wait(run_id)
    data = client.get(f"/api/v1/runs/{run_id}").json()

    assert data["status"] == "completed"
    assert data["model"] == "scripted-fake"
    assert data["report"]["findings"][0]["status"] == "verified"
    assert data["stats"]["tool_calls"] == 1
    assert data["stats"]["files_examined"] == ["app/main.py"]

    events = client.get(f"/api/v1/runs/{run_id}/events").json()["events"]
    types = [event["type"] for event in events]
    assert types[0] == "run_created" and types[-1] == "run_finished"
    assert {"plan", "tool_call", "tool_result", "report"} <= set(types)

    after = events[2]["id"]
    later = client.get(f"/api/v1/runs/{run_id}/events", params={"after": after}).json()["events"]
    assert all(event["id"] > after for event in later)

    listed = client.get("/api/v1/runs", params={"workspace_id": workspace}).json()
    assert [run["id"] for run in listed] == [run_id]


def test_events_do_not_store_file_contents(workspace, monkeypatch):
    use_model(monkeypatch, ScriptedChatModel(good_script()))
    run_id = start(workspace).json()["id"]
    run_manager.wait(run_id)

    events = database.list_events(run_id)

    assert "return a - b" not in str(events)


def test_sse_stream_replays_events_and_ends(workspace, monkeypatch):
    use_model(monkeypatch, ScriptedChatModel(good_script()))
    run_id = start(workspace).json()["id"]
    run_manager.wait(run_id)

    with client.stream("GET", f"/api/v1/runs/{run_id}/stream") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        body = "".join(response.iter_text())

    assert "event: plan" in body
    assert "event: run_finished" in body
    assert body.rstrip().endswith('data: {"status": "completed"}')


def test_cancel_running_run(workspace, monkeypatch):
    entered, proceed = threading.Event(), threading.Event()

    def slow_step(_messages):
        entered.set()
        proceed.wait(5)
        return tool_call_message("list_files", {})

    use_model(monkeypatch, ScriptedChatModel([AIMessage("plan"), slow_step]))
    run_id = start(workspace).json()["id"]
    assert entered.wait(5)

    response = client.post(f"/api/v1/runs/{run_id}/cancel")
    proceed.set()

    assert response.status_code == 202
    assert run_manager.wait(run_id)["status"] == "cancelled"
    types = [e["type"] for e in database.list_events(run_id)]
    assert "cancel_requested" in types and "cancelled" in types


def test_cannot_delete_workspace_during_run(workspace, monkeypatch):
    entered, proceed = threading.Event(), threading.Event()

    def slow_plan(_messages):
        entered.set()
        proceed.wait(5)
        return AIMessage("plan")

    use_model(
        monkeypatch,
        ScriptedChatModel([slow_plan, tool_call_message(REPORT_TOOL_NAME, {"summary": "x"})]),
    )
    run_id = start(workspace).json()["id"]
    assert entered.wait(5)

    response = client.delete(f"/api/v1/workspaces/{workspace}")
    proceed.set()
    run_manager.wait(run_id)

    assert response.status_code == 409
    assert client.delete(f"/api/v1/workspaces/{workspace}").status_code == 204


def test_failed_llm_marks_run_failed(workspace, monkeypatch):
    use_model(monkeypatch, ScriptedChatModel([]))  # runs out immediately
    run_id = start(workspace).json()["id"]

    data = run_manager.wait(run_id)

    assert data["status"] == "failed"
    assert "no more responses" in data["error"]


def test_missing_llm_config_returns_503(workspace, monkeypatch):
    def not_configured():
        raise LLMNotConfiguredError("GROQ_API_KEY is not set.")

    monkeypatch.setattr(run_service, "create_chat_model", not_configured)

    response = start(workspace)

    assert response.status_code == 503
    assert "GROQ_API_KEY" in response.json()["detail"]
    assert database.list_runs() == []


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        ({"workspace_id": "not-a-uuid", "task": "x"}, 400),
        ({"task": "x"}, 422),
        ({"workspace_id": "WS", "task": "   "}, 400),
        ({"workspace_id": "WS", "task": "x" * 5_000}, 400),
        ({"workspace_id": "WS", "task": "x", "unexpected": True}, 422),
    ],
)
def test_create_run_validation(workspace, monkeypatch, payload, code):
    use_model(monkeypatch, ScriptedChatModel(good_script()))
    if payload.get("workspace_id") == "WS":
        payload = {**payload, "workspace_id": workspace}

    assert client.post("/api/v1/runs", json=payload).status_code == code


def test_unknown_workspace_and_run(workspace, monkeypatch):
    use_model(monkeypatch, ScriptedChatModel(good_script()))

    assert start(str(uuid4())).status_code == 404
    missing = str(uuid4())
    assert client.get(f"/api/v1/runs/{missing}").status_code == 404
    assert client.post(f"/api/v1/runs/{missing}/cancel").status_code == 404
    assert client.get(f"/api/v1/runs/{missing}/events").status_code == 404
    assert client.get(f"/api/v1/runs/{missing}/stream").status_code == 404


def test_interrupted_runs_marked_failed_on_startup(workspace):
    database.insert_run("r-1", workspace, "task", "m")
    database.update_run("r-1", status="running")

    with TestClient(app):
        pass

    run = database.get_run("r-1")
    assert run["status"] == "failed"
    assert "restarted" in run["error"]


def test_ui_served_or_explains_how_to_build():
    response = client.get("/ui/", follow_redirects=True)

    if response.status_code == 200:
        assert '<div id="root">' in response.text
    else:
        assert response.status_code in (404, 503)
        fallback = client.get("/ui")
        assert fallback.status_code == 503 and "npm run build" in fallback.text
