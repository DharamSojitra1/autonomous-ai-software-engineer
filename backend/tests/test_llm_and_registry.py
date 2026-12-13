from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import SecretStr

from app.agent.llm import (
    GroqChatModel,
    LLMError,
    LLMNotConfiguredError,
    LLMQuotaError,
    ScriptedChatModel,
    _translate_error,
    create_chat_model,
)
from app.config import get_settings
from app.tools.registry import UNTRUSTED_NOTICE, ToolExecutor, tool_schemas

# --- LLM wrapper -------------------------------------------------------------


def test_groq_requires_api_key(monkeypatch):
    monkeypatch.setattr(get_settings(), "groq_api_key", None)

    with pytest.raises(LLMNotConfiguredError, match="GROQ_API_KEY"):
        create_chat_model()


def test_groq_model_is_built_from_central_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("test-key-not-real"))
    monkeypatch.setattr(settings, "llm_model", "some/model-id")

    model = create_chat_model()

    assert isinstance(model, GroqChatModel)
    assert model.model_name == "some/model-id"


def test_unknown_provider_rejected(monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_provider", "nope")

    with pytest.raises(LLMNotConfiguredError):
        create_chat_model()


def test_error_translation():
    class RateLimitError(Exception):
        pass

    class APITimeoutError(Exception):
        pass

    assert isinstance(_translate_error(RateLimitError("slow down")), LLMQuotaError)
    assert "timed out" in str(_translate_error(APITimeoutError()))
    generic = _translate_error(RuntimeError("boom"))
    assert isinstance(generic, LLMError) and not isinstance(generic, LLMQuotaError)


class BadRequestError(Exception):
    """Shaped like groq.BadRequestError for a schema-rejected tool call."""

    status_code = 400

    def __init__(
        self,
        message="Tool call validation failed: missing properties: 'title'",
        failed_generation='{"name": "submit_report", "arguments": {"file": "a.py"}}',
    ):
        super().__init__(f"Error code: 400 - {message}")
        self.body = {
            "error": {
                "message": message,
                "code": "tool_use_failed",
                "failed_generation": failed_generation,
            }
        }


class FlakyClient:
    def __init__(self, failures: list[Exception]):
        self.failures = failures
        self.calls: list[list] = []

    def bind_tools(self, tools, tool_choice=None):
        return self

    def invoke(self, messages):
        self.calls.append(list(messages))
        if self.failures:
            raise self.failures.pop(0)
        return AIMessage("ok")


def groq_with(monkeypatch, client: FlakyClient) -> GroqChatModel:
    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("test-key-not-real"))
    model = create_chat_model()
    model._client = client
    return model


def test_rejected_tool_call_is_retried_with_the_error(monkeypatch):
    client = FlakyClient([BadRequestError()])
    model = groq_with(monkeypatch, client)

    reply = model.invoke([HumanMessage("task")], tools=[{"type": "function"}])

    assert reply.content == "ok"
    assert len(client.calls) == 2
    repair = client.calls[1][-1]
    assert isinstance(repair, HumanMessage)
    assert "missing properties: 'title'" in repair.content
    assert len(client.calls[0]) == 1  # the caller's message list is not mutated


def test_tool_call_repairs_are_bounded(monkeypatch):
    client = FlakyClient([BadRequestError() for _ in range(5)])
    model = groq_with(monkeypatch, client)

    with pytest.raises(LLMError, match="Tool call validation failed"):
        model.invoke([HumanMessage("task")], tools=[{"type": "function"}])

    assert len(client.calls) == 3


def test_other_bad_requests_are_not_retried(monkeypatch):
    client = FlakyClient([BadRequestError("context length exceeded")])
    model = groq_with(monkeypatch, client)

    with pytest.raises(LLMError, match="context length"):
        model.invoke([HumanMessage("task")])

    assert len(client.calls) == 1


def test_scripted_model_records_calls_and_runs_out():
    model = ScriptedChatModel([AIMessage("hi")])

    assert model.invoke([HumanMessage("x")]).content == "hi"
    assert model.calls[0]["tools"] == []
    with pytest.raises(LLMError):
        model.invoke([HumanMessage("again")])


# --- Tool registry -----------------------------------------------------------


@pytest.fixture
def executor(tmp_path: Path) -> ToolExecutor:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_bytes(b"def alpha():\n    return 1\n")
    (tmp_path / "pkg" / "b.py").write_bytes(b"def beta():\n    return alpha()\n")
    (tmp_path / ".env").write_bytes(b"SECRET=1\n")
    return ToolExecutor(tmp_path, max_output_chars=2_000)


def test_schemas_cover_only_read_only_tools():
    names = {schema["function"]["name"] for schema in tool_schemas()}
    assert names == {"list_files", "read_file", "search_code"}


def test_list_files_hides_env(executor):
    result = executor.execute("list_files", {})

    assert result.ok
    assert "pkg/a.py" in result.output
    assert ".env" not in result.output
    assert result.output.startswith(UNTRUSTED_NOTICE)


def test_read_file_numbers_lines_and_records_evidence(executor):
    result = executor.execute("read_file", {"path": "pkg/b.py", "start_line": 2})

    assert result.ok
    assert "    2| " in result.output
    assert result.paths == ("pkg/b.py",)


def test_search_records_matching_paths(executor):
    result = executor.execute("search_code", {"query": "alpha"})

    assert result.ok
    assert set(result.paths) == {"pkg/a.py", "pkg/b.py"}


@pytest.mark.parametrize(
    ("name", "args", "message"),
    [
        ("run_shell", {"cmd": "ls"}, "not available"),
        ("read_file", {"path": "../outside.txt"}, "Invalid repository path"),
        ("read_file", {"path": "/etc/passwd"}, "Invalid repository path"),
        ("read_file", {"path": ".env"}, "not available"),
        ("read_file", {"path": "missing.py"}, "not found"),
        ("read_file", {"path": "pkg/a.py", "extra": 1}, "invalid arguments"),
        ("read_file", {"path": "pkg/a.py", "start_line": 0}, "invalid arguments"),
        ("search_code", {"query": ""}, "invalid arguments"),
        ("read_file", "not-a-dict", "JSON object"),
    ],
)
def test_rejected_calls_return_errors_not_exceptions(executor, name, args, message):
    result = executor.execute(name, args)

    assert not result.ok
    assert message in result.output
    assert result.paths == ()


def test_large_output_is_truncated(tmp_path: Path):
    (tmp_path / "big.py").write_bytes(b"x = 1\n" * 2_000)
    result = ToolExecutor(tmp_path, max_output_chars=500).execute("read_file", {"path": "big.py"})

    assert result.ok and result.truncated
    assert "Output truncated" in result.output
    assert len(result.output) < 800


def test_finding_status_defaults_to_hypothesis_and_evidence_is_accepted():
    from app.agent.report import InvestigationReport

    report = InvestigationReport.model_validate(
        {
            "summary": "s",
            "findings": [
                {"title": "t", "explanation": "e", "path": "a.py", "evidence": "return a - b"}
            ],
        }
    )

    assert report.findings[0].status == "hypothesis"
    assert report.findings[0].evidence == "return a - b"


def test_finding_accepts_the_shape_the_real_model_sends():
    """Shapes taken from rejected tool calls in the 2026-12-13 Groq run."""
    from app.agent.report import Finding, InvestigationReport, verify_report

    report = InvestigationReport.model_validate(
        {
            "summary": "s",
            "findings": [
                {
                    "path": "stats/mean.py",
                    "start_line": 5,
                    "description": "mean() divides by len - 1. It should use len.",
                    "verified": True,
                },
                {"path": "a.py", "description": "Missing lower().", "status": "verified"},
                {"path": "b.py", "description": "Maybe.", "verified": False},
            ],
        }
    )
    first, second, third = report.findings
    assert first.status == "verified"
    assert first.title == "mean() divides by len - 1"
    assert first.explanation == "mean() divides by len - 1. It should use len."
    assert second.status == "verified" and second.title == "Missing lower()."
    assert third.status == "hypothesis"
    # An explicit status wins over the boolean.
    assert Finding.model_validate(
        {"title": "t", "status": "hypothesis", "verified": True}
    ).status == ("hypothesis")

    checked = verify_report(
        report, evidence_paths={"stats/mean.py"}, workspace_files={"stats/mean.py", "a.py", "b.py"}
    )
    out = checked["findings"]
    assert set(out[0]) == {
        "title",
        "explanation",
        "path",
        "start_line",
        "end_line",
        "status",
        "evidence",
    }
    assert out[0]["status"] == "verified"
    # Claimed verified without reading the file: still downgraded by the server.
    assert out[1]["status"] == "hypothesis"


def test_finding_needs_some_text():
    from pydantic import ValidationError

    from app.agent.report import Finding

    with pytest.raises(ValidationError):
        Finding.model_validate({"path": "a.py", "status": "verified"})


def test_report_schema_sent_to_provider_allows_both_spellings():
    from app.agent.report import report_tool_schema

    schema = report_tool_schema()["function"]["parameters"]
    finding = schema["$defs"]["Finding"]
    assert "required" not in finding or not finding["required"]
    assert {"description", "verified", "title", "explanation"} <= set(finding["properties"])
    assert finding.get("additionalProperties") is False


def test_rejections_are_recorded_with_what_the_model_sent(monkeypatch, caplog):
    client = FlakyClient([BadRequestError()])
    model = groq_with(monkeypatch, client)

    with caplog.at_level("INFO"):
        model.invoke([HumanMessage("task")], tools=[{"type": "function"}])

    [rejection] = model.tool_call_rejections
    assert "missing properties: 'title'" in rejection.message
    assert '"file": "a.py"' in rejection.failed_generation
    assert (rejection.attempt, rejection.gave_up) == (1, False)
    # The application log records the fact, not the model's output.
    assert "a.py" not in caplog.text and "rejected a tool call" in caplog.text


def test_final_rejection_is_marked_and_secrets_are_redacted(monkeypatch):
    key = "AKIA" + "ABCDEFGHIJKLMNOP"
    client = FlakyClient(
        [BadRequestError(failed_generation=f'{{"key": "{key}"}}') for _ in range(3)]
    )
    model = groq_with(monkeypatch, client)

    with pytest.raises(LLMError):
        model.invoke([HumanMessage("task")], tools=[{"type": "function"}])

    assert [r.gave_up for r in model.tool_call_rejections] == [False, False, True]
    assert all(key not in (r.failed_generation or "") for r in model.tool_call_rejections)


def test_failed_generation_is_size_capped(monkeypatch):
    client = FlakyClient([BadRequestError(failed_generation="x" * 50_000)])
    model = groq_with(monkeypatch, client)

    model.invoke([HumanMessage("task")], tools=[{"type": "function"}])

    assert len(model.tool_call_rejections[0].failed_generation) == 2_000
