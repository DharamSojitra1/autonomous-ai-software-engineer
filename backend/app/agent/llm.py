"""LLM provider wrapper.

All model access goes through ``ChatModel`` so the provider, model name, timeouts
and retries live in one place, and tests can swap in ``ScriptedChatModel``
without network access.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from itertools import count
from typing import Any, Protocol

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from app.config import Settings, get_settings
from app.core.redaction import redact_secrets

logger = logging.getLogger(__name__)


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
        # Tool calls the provider rejected during this model's lifetime (one model
        # is created per run or evaluation task), kept for diagnosis.
        self.tool_call_rejections: list[ToolCallRejection] = []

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

        history = list(messages)
        for attempt in range(MAX_TOOL_CALL_REPAIRS + 1):
            try:
                result = runnable.invoke(history)
                break
            except Exception as exc:  # provider SDKs raise many exception types
                rejection = _tool_call_rejection(exc)
                if rejection is None:
                    raise _translate_error(exc) from exc
                rejection.attempt = attempt + 1
                rejection.gave_up = attempt == MAX_TOOL_CALL_REPAIRS
                self.tool_call_rejections.append(rejection)
                # Content stays out of the application log; only the fact is logged.
                logger.info(
                    "Provider rejected a tool call (attempt %d%s).",
                    rejection.attempt,
                    ", giving up" if rejection.gave_up else "",
                )
                if rejection.gave_up:
                    raise _translate_error(exc) from exc
                # The provider validated the tool arguments against the schema and
                # refused them. Show the model the error and let it try again.
                history = [
                    *history,
                    HumanMessage(TOOL_CALL_REPAIR_PROMPT.format(error=rejection.message)),
                ]

        if not isinstance(result, AIMessage):
            raise LLMError("The model returned an unexpected response type.")
        return result


# Groq checks tool-call arguments against the JSON schema server-side and returns
# HTTP 400 ("tool_use_failed") when they do not match, instead of passing them on.
MAX_TOOL_CALL_REPAIRS = 2
TOOL_CALL_REPAIR_PROMPT = (
    "Your last tool call was rejected because its arguments did not match the tool's "
    "schema: {error}\nCall the tool again using exactly the parameter names and types "
    "in its schema, with no extra properties."
)


MAX_REJECTION_MESSAGE_CHARS = 600
MAX_FAILED_GENERATION_CHARS = 2_000


@dataclass
class ToolCallRejection:
    """A tool call the provider refused: its schema errors and what the model sent.

    ``failed_generation`` is the model's raw output, which can echo repository
    content, so it is secret-redacted and size-capped, and only stored in run
    diagnostics (evaluation results), never written to the application log.
    """

    message: str
    failed_generation: str | None = None
    attempt: int = 0
    gave_up: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _tool_call_rejection(exc: Exception) -> ToolCallRejection | None:
    """Describe the rejection if the provider refused a malformed tool call."""
    if getattr(exc, "status_code", None) != 400:
        return None
    text = str(exc)
    if "tool_use_failed" not in text and "Tool call validation failed" not in text:
        return None
    body = getattr(exc, "body", None)
    error = body.get("error", body) if isinstance(body, dict) else None
    error = error if isinstance(error, dict) else {}
    message, _ = redact_secrets(str(error.get("message") or text)[:MAX_REJECTION_MESSAGE_CHARS])
    generation = error.get("failed_generation")
    if generation is not None:
        generation, _ = redact_secrets(str(generation)[:MAX_FAILED_GENERATION_CHARS])
    return ToolCallRejection(message=message, failed_generation=generation)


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
