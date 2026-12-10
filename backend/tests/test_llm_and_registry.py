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
