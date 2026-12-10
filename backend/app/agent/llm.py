"""LLM provider wrapper.

All model access goes through ``ChatModel`` so the provider, model name, timeouts
and retries live in one place, and tests can swap in ``ScriptedChatModel``
without network access.
"""

from collections.abc import Callable, Sequence
from itertools import count
from typing import Any, Protocol

from langchain_core.messages import AIMessage, BaseMessage

from app.config import Settings, get_settings


class LLMError(RuntimeError):
    """The model call failed (network, provider error, bad response)."""


class LLMQuotaError(LLMError):
    """The provider rejected the call because of rate limits or quota."""


class LLMNotConfiguredError(LLMError):
    """No usable provider configuration (for example a missing API key)."""


class ChatModel(Protocol):
    model_name: str

    def invoke(
        self,
        messages: Sequence[BaseMessage],
        *,
        tools: Sequence[dict[str, Any]] = (),
        tool_choice: str | None = None,
    ) -> AIMessage: ...


class GroqChatModel:
    """Groq via langchain-groq, with bounded retries and a request timeout."""

    def __init__(self, settings: Settings) -> None:
        if settings.groq_api_key is None or not settings.groq_api_key.get_secret_value():
            raise LLMNotConfiguredError(
                "GROQ_API_KEY is not set. Add it to backend/.env to run the agent."
            )

        from langchain_groq import ChatGroq

        self.model_name = settings.llm_model
        self._client = ChatGroq(
            model=settings.llm_model,
            api_key=settings.groq_api_key,
            temperature=settings.llm_temperature,
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )

    def invoke(
        self,
        messages: Sequence[BaseMessage],
        *,
        tools: Sequence[dict[str, Any]] = (),
        tool_choice: str | None = None,
    ) -> AIMessage:
        runnable: Any = self._client
        if tools:
            runnable = self._client.bind_tools(list(tools), tool_choice=tool_choice)

        try:
            result = runnable.invoke(list(messages))
        except Exception as exc:  # provider SDKs raise many exception types
            raise _translate_error(exc) from exc

        if not isinstance(result, AIMessage):
            raise LLMError("The model returned an unexpected response type.")
        return result


def _translate_error(exc: Exception) -> LLMError:
    name = type(exc).__name__
    status = getattr(exc, "status_code", None)
    message = str(exc)[:300]
    if name == "RateLimitError" or status == 429:
        return LLMQuotaError(
            "The LLM provider rate limit or quota was exceeded. Wait and try again."
        )
    if "Timeout" in name:
        return LLMError("The LLM request timed out.")
    return LLMError(f"LLM call failed ({name}): {message}")


def create_chat_model(settings: Settings | None = None) -> ChatModel:
    settings = settings or get_settings()
    if settings.llm_provider == "groq":
        return GroqChatModel(settings)
    raise LLMNotConfiguredError(f"Unsupported LLM provider: {settings.llm_provider!r}")


# --- Test double -------------------------------------------------------------

ScriptStep = AIMessage | Callable[[Sequence[BaseMessage]], AIMessage]
_ids = count(1)


def tool_call_message(name: str, args: dict[str, Any], content: str = "") -> AIMessage:
    """Build an AIMessage that requests a single tool call."""
    return AIMessage(
        content=content,
        tool_calls=[{"name": name, "args": args, "id": f"call_{next(_ids)}", "type": "tool_call"}],
    )


class ScriptedChatModel:
    """Deterministic fake model that replays a fixed script of responses.

    Each step is an ``AIMessage`` or a callable that receives the messages and
    returns one. Every call is recorded for assertions. Running past the end
    of the script raises ``LLMError``.
    """

    model_name = "scripted-fake"

    def __init__(self, script: Sequence[ScriptStep]) -> None:
        self._script = list(script)
        self.calls: list[dict[str, Any]] = []

    def invoke(
        self,
        messages: Sequence[BaseMessage],
        *,
        tools: Sequence[dict[str, Any]] = (),
        tool_choice: str | None = None,
    ) -> AIMessage:
        self.calls.append(
            {
                "messages": list(messages),
                "tools": [tool["function"]["name"] for tool in tools],
                "tool_choice": tool_choice,
            }
        )
        if not self._script:
            raise LLMError("Scripted model has no more responses.")
        step = self._script.pop(0)
        return step(messages) if callable(step) else step
