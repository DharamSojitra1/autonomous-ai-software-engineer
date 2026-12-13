from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from app.agent.graph import KEEP_RECENT_TOOL_OUTPUTS, AgentDeps, _compact, run_investigation
from app.agent.llm import LLMError, ScriptedChatModel, tool_call_message
from app.agent.report import REPORT_TOOL_NAME
from app.config import get_settings

REPORT = {
    "summary": "Lookup does not normalize email case.",
    "findings": [
        {
            "title": "find_by_email uses the raw email",
            "explanation": "register() lowercases but find_by_email() does not.",
            "path": "auth/users.py",
            "start_line": 8,
            "end_line": 9,
            "status": "verified",
        }
    ],
    "relevant_files": ["auth/users.py"],
}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "auth").mkdir()
    (tmp_path / "auth" / "users.py").write_bytes(
        b"class UserRegistry:\n    def find_by_email(self, email):\n        return email\n"
    )
    (tmp_path / "auth" / "tokens.py").write_bytes(b"def make_token():\n    return 'x'\n")
    return tmp_path


def run(model, repo, events=None, **kwargs):
    events = [] if events is None else events
    deps = AgentDeps(
        llm=model,
        workspace=repo,
        settings=get_settings(),
        emit=lambda t, d: events.append((t, d)),
        **kwargs,
    )
    return run_investigation("Uppercase emails cannot log in.", deps)


def test_happy_path_produces_verified_report(repo):
    events: list = []
    model = ScriptedChatModel(
        [
            AIMessage("- search for find_by_email"),
            tool_call_message("search_code", {"query": "find_by_email"}),
            tool_call_message("read_file", {"path": "auth/users.py"}),
            tool_call_message(REPORT_TOOL_NAME, REPORT),
        ]
    )

    state = run(model, repo, events)

    assert state["status"] == "completed"
    assert state["report"]["findings"][0]["status"] == "verified"
    assert state["report"]["relevant_files"] == ["auth/users.py"]
    assert state["iterations"] == 3 and state["tool_calls"] == 2
    assert [t for t, _ in events][:2] == ["plan", "tool_call"]
    # The plan call gets no tools; investigation calls get repo tools + report tool.
    assert model.calls[0]["tools"] == []
    assert set(model.calls[1]["tools"]) == {
        "list_files",
        "read_file",
        "search_code",
        REPORT_TOOL_NAME,
    }


def test_task_and_untrusted_framing_reach_the_model(repo):
    model = ScriptedChatModel([AIMessage("plan"), tool_call_message(REPORT_TOOL_NAME, REPORT)])

    run(model, repo)

    first_prompt = model.calls[0]["messages"]
    assert "UNTRUSTED DATA" in first_prompt[0].content
    assert "Uppercase emails cannot log in." in first_prompt[1].content
    assert "auth/users.py" in first_prompt[1].content


def test_unread_verified_claim_is_downgraded(repo):
    model = ScriptedChatModel([AIMessage("plan"), tool_call_message(REPORT_TOOL_NAME, REPORT)])

    state = run(model, repo)

    finding = state["report"]["findings"][0]
    assert finding["status"] == "hypothesis"
    assert state["report"]["verification_notes"]


def test_iteration_limit_forces_report(repo, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_max_iterations", 2)
    events: list = []
    model = ScriptedChatModel(
        [
            AIMessage("plan"),
            tool_call_message("list_files", {}),
            tool_call_message("list_files", {}),
            tool_call_message(REPORT_TOOL_NAME, {"summary": "Partial.", "findings": []}),
        ]
    )

    state = run(model, repo, events)

    assert state["status"] == "completed"
    assert state["stop_reason"] == "iteration limit reached"
    assert ("limit_reached", {"reason": "iteration limit reached"}) in events
    assert model.calls[-1]["tool_choice"] == REPORT_TOOL_NAME
    assert model.calls[-1]["tools"] == [REPORT_TOOL_NAME]


def test_tool_call_limit(repo, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_max_tool_calls", 1)
    model = ScriptedChatModel(
        [
            AIMessage("plan"),
            tool_call_message("list_files", {}),
            tool_call_message(REPORT_TOOL_NAME, {"summary": "Stopped.", "findings": []}),
        ]
    )

    state = run(model, repo)

    assert state["tool_calls"] == 1
    assert state["stop_reason"] == "tool-call limit reached"


def test_time_limit(repo):
    model = ScriptedChatModel(
        [AIMessage("plan"), tool_call_message(REPORT_TOOL_NAME, {"summary": "Out of time."})]
    )

    state = run(model, repo, deadline=1.0)  # monotonic time 1.0 is long past

    assert state["stop_reason"] == "time limit reached"
    assert state["status"] == "completed"


def test_model_stopping_without_report_is_asked_for_one(repo):
    model = ScriptedChatModel(
        [
            AIMessage("plan"),
            AIMessage("I think it's in users.py."),
            tool_call_message(REPORT_TOOL_NAME, {"summary": "users.py"}),
        ]
    )

    state = run(model, repo)

    assert state["status"] == "completed"
    assert "without submitting" in state["stop_reason"]


def test_invalid_report_gets_one_retry(repo):
    model = ScriptedChatModel(
        [
            AIMessage("plan"),
            tool_call_message(REPORT_TOOL_NAME, {"findings": []}),  # missing summary
            tool_call_message(REPORT_TOOL_NAME, {"summary": "Fixed report."}),
        ]
    )

    state = run(model, repo)

    assert state["status"] == "completed"
    assert state["report"]["summary"] == "Fixed report."


def test_two_invalid_reports_fail(repo):
    model = ScriptedChatModel(
        [
            AIMessage("plan"),
            tool_call_message(REPORT_TOOL_NAME, {"bad": 1}),
            tool_call_message(REPORT_TOOL_NAME, {"bad": 2}),
        ]
    )

    state = run(model, repo)

    assert state["status"] == "failed"
    assert "invalid report" in state["error"]


def test_llm_error_fails_run(repo):
    def boom(_messages):
        raise LLMError("provider down")

    state = run(ScriptedChatModel([AIMessage("plan"), boom]), repo)

    assert state["status"] == "failed"
    assert state["error"] == "provider down"


def test_cancellation_stops_before_next_model_call(repo):
    flag = {"cancel": False}

    def cancel_after_tool(_messages):
        flag["cancel"] = True
        return tool_call_message("list_files", {})

    model = ScriptedChatModel([AIMessage("plan"), cancel_after_tool])

    state = run(model, repo, is_cancelled=lambda: flag["cancel"])

    assert state["status"] == "cancelled"
    assert len(model.calls) == 2  # no further model calls after cancellation


def test_compaction_keeps_recent_tool_outputs():
    messages = []
    for i in range(KEEP_RECENT_TOOL_OUTPUTS + 3):
        messages.append(AIMessage("", tool_calls=[{"name": "x", "args": {}, "id": f"c{i}"}]))
        messages.append(ToolMessage(f"notice\nheader {i}\nbody {i}", tool_call_id=f"c{i}"))

    compacted = _compact(messages)
    tool_messages = [m for m in compacted if isinstance(m, ToolMessage)]

    assert len(compacted) == len(messages)
    assert all("omitted" in m.content for m in tool_messages[:3])
    assert all("body" in m.content for m in tool_messages[3:])
    assert "header 0" in tool_messages[0].content
