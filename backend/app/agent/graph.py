"""Bounded investigation (and optional patch proposal) workflow built with LangGraph.

    plan -> agent <-> tools
              |        |
              v        v
        finalize <- summarize   (forced report when limits are hit)
           |
           v  (mode == "fix")
     propose_agent <-> tools
           |
           v
     validate_patch -> (repair: back to propose_agent, bounded)

The agent never writes to the workspace. A proposed patch is validated in
memory and stored for human review; applying it is a separate, approved step.

Limits (iterations, tool calls, wall-clock time, cancellation) are checked in
code before every model call and after every tool round.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import ValidationError

from app.agent import prompts
from app.agent.llm import ChatModel, LLMError
from app.agent.report import (
    REPORT_TOOL_NAME,
    InvestigationReport,
    report_tool_schema,
    verify_report,
)
from app.config import Settings
from app.patching.patches import (
    PATCH_TOOL_NAME,
    PatchSubmission,
    patch_tool_schema,
    validate_patch,
)
from app.services.repository_service import list_repository_files
from app.tools.registry import ToolExecutor, tool_schemas

EmitFn = Callable[[str, dict[str, Any]], None]
CancelFn = Callable[[], bool]

RunStatus = Literal["running", "completed", "failed", "cancelled"]

# Older tool outputs are replaced by a short stub before each model call so the
# context stays small (free-tier token-per-minute limits are low).
KEEP_RECENT_TOOL_OUTPUTS = 4
MAX_OVERVIEW_FILES = 200


class AgentState(TypedDict, total=False):
    task: str
    messages: Annotated[list[AnyMessage], add_messages]
    plan: str
    iterations: int
    tool_calls: int
    evidence_paths: list[str]
    report_attempts: int
    status: RunStatus
    stop_reason: str | None
    report: dict[str, Any] | None
    error: str | None
    usage: dict[str, int]
    phase: Literal["investigate", "propose"]
    patch_iterations: int
    patch_attempts: int
    patch: dict[str, Any] | None


@dataclass
class AgentDeps:
    llm: ChatModel
    workspace: Path
    settings: Settings
    emit: EmitFn = lambda event_type, data: None
    is_cancelled: CancelFn = lambda: False
    deadline: float = field(default=0.0)
    mode: Literal["investigate", "fix"] = "investigate"

    def __post_init__(self) -> None:
        if not self.deadline:
            self.deadline = time.monotonic() + self.settings.agent_timeout_seconds


def _add_usage(usage: dict[str, int] | None, message: AIMessage) -> dict[str, int]:
    total = dict(usage or {"input_tokens": 0, "output_tokens": 0, "llm_calls": 0})
    meta = message.usage_metadata or {}
    total["input_tokens"] += int(meta.get("input_tokens", 0) or 0)
    total["output_tokens"] += int(meta.get("output_tokens", 0) or 0)
    total["llm_calls"] += 1
    return total


def _compact(messages: list[AnyMessage]) -> list[AnyMessage]:
    tool_indexes = [i for i, m in enumerate(messages) if isinstance(m, ToolMessage)]
    old = set(tool_indexes[:-KEEP_RECENT_TOOL_OUTPUTS])
    if not old:
        return messages
    compacted: list[AnyMessage] = []
    for index, message in enumerate(messages):
        if index in old:
            first_line = str(message.content).split("\n", 2)[1:2] or [""]
            compacted.append(
                ToolMessage(
                    content=f"[Earlier tool output omitted to save context: {first_line[0][:150]}]",
                    tool_call_id=message.tool_call_id,
                )
            )
        else:
            compacted.append(message)
    return compacted


def _stop_reason(state: AgentState, deps: AgentDeps) -> str | None:
    settings = deps.settings
    if deps.is_cancelled():
        return "cancelled"
    if time.monotonic() >= deps.deadline:
        return "time limit reached"
    if state.get("iterations", 0) >= settings.agent_max_iterations:
        return "iteration limit reached"
    if state.get("tool_calls", 0) >= settings.agent_max_tool_calls:
        return "tool-call limit reached"
    return None


def build_graph(deps: AgentDeps):
    executor = ToolExecutor(
        deps.workspace, max_output_chars=deps.settings.agent_max_tool_output_chars
    )
    repo_tools = tool_schemas()
    all_tools = [*repo_tools, report_tool_schema()]
    propose_tools = [*repo_tools, patch_tool_schema()]
    settings = deps.settings

    def fail(message: str) -> AgentState:
        deps.emit("error", {"message": message})
        return {"status": "failed", "error": message}

    # --- nodes ---------------------------------------------------------------

    def plan_node(state: AgentState) -> AgentState:
        files = list_repository_files(deps.workspace)
        overview = "\n".join(files[:MAX_OVERVIEW_FILES])
        if len(files) > MAX_OVERVIEW_FILES:
            overview += f"\n... and {len(files) - MAX_OVERVIEW_FILES} more (use list_files)"
        messages: list[AnyMessage] = [
            SystemMessage(prompts.SYSTEM_PROMPT),
            HumanMessage(prompts.task_message(state["task"], overview or "(no files)")),
        ]
        try:
            reply = deps.llm.invoke(messages)
        except LLMError as exc:
            return {"messages": messages, **fail(str(exc))}

        plan_text = str(reply.content).strip()[:2_000] or "(no plan given)"
        deps.emit("plan", {"plan": plan_text})
        return {
            "messages": [
                *messages,
                AIMessage(plan_text),
                HumanMessage(prompts.INVESTIGATE_INSTRUCTION),
            ],
            "plan": plan_text,
            "usage": _add_usage(state.get("usage"), reply),
        }

    def agent_node(state: AgentState) -> AgentState:
        reason = _stop_reason(state, deps)
        if reason == "cancelled":
            return {"status": "cancelled", "stop_reason": reason}
        if reason:
            deps.emit("limit_reached", {"reason": reason})
            return {"stop_reason": reason}

        try:
            reply = deps.llm.invoke(_compact(state["messages"]), tools=all_tools)
        except LLMError as exc:
            return fail(str(exc))

        if str(reply.content).strip():
            deps.emit("model_message", {"text": str(reply.content).strip()[:1_000]})
        return {
            "messages": [reply],
            "iterations": state.get("iterations", 0) + 1,
            "usage": _add_usage(state.get("usage"), reply),
        }

    def tools_node(state: AgentState) -> AgentState:
        last = state["messages"][-1]
        assert isinstance(last, AIMessage)
        count = state.get("tool_calls", 0)
        evidence = list(state.get("evidence_paths", []))
        outputs: list[AnyMessage] = []

        limit = settings.agent_max_tool_calls
        if state.get("phase") == "propose":
            limit += settings.agent_max_patch_iterations

        for call in last.tool_calls:
            name, args, call_id = call["name"], call.get("args", {}), call["id"]
            if count >= limit:
                outputs.append(ToolMessage("Error: tool-call limit reached.", tool_call_id=call_id))
                continue
            count += 1
            deps.emit("tool_call", {"name": name, "args": _safe_args(args)})
            result = executor.execute(name, args)
            if result.ok:
                evidence.extend(p for p in result.paths if p not in evidence)
            body = result.output.split("\n", 2)
            summary = (body[1] if result.ok and len(body) > 1 else body[0])[:200]
            deps.emit(
                "tool_result",
                {"name": name, "ok": result.ok, "summary": summary, "truncated": result.truncated},
            )
            outputs.append(ToolMessage(result.output, tool_call_id=call_id))

        return {"messages": outputs, "tool_calls": count, "evidence_paths": evidence}

    def summarize_node(state: AgentState) -> AgentState:
        reason = state.get("stop_reason") or "the model stopped without submitting a report"
        messages = [
            *_compact(state["messages"]),
            HumanMessage(prompts.FORCE_REPORT_INSTRUCTION.format(reason=reason)),
        ]
        try:
            reply = deps.llm.invoke(
                messages, tools=[report_tool_schema()], tool_choice=REPORT_TOOL_NAME
            )
        except LLMError as exc:
            return fail(str(exc))
        return {
            "messages": [messages[-1], reply],
            "stop_reason": reason,
            "usage": _add_usage(state.get("usage"), reply),
        }

    def finalize_node(state: AgentState) -> AgentState:
        last = state["messages"][-1]
        call = next(
            (c for c in getattr(last, "tool_calls", []) if c["name"] == REPORT_TOOL_NAME), None
        )
        attempts = state.get("report_attempts", 0) + 1
        if call is None:
            return {**fail("The model did not submit a report."), "report_attempts": attempts}

        try:
            report = InvestigationReport.model_validate(call.get("args", {}))
        except ValidationError as exc:
            message = f"Error: the report was invalid: {exc.errors()[0]['msg']}"
            replies: list[AnyMessage] = [
                ToolMessage(
                    message if c["name"] == REPORT_TOOL_NAME else "Not executed.",
                    tool_call_id=c["id"],
                )
                for c in last.tool_calls
            ]
            if attempts >= 2:
                return {
                    "messages": replies,
                    **fail("The model submitted an invalid report."),
                    "report_attempts": attempts,
                }
            return {
                "messages": replies,
                "report_attempts": attempts,
                "stop_reason": "the previous report was invalid",
            }

        verified = verify_report(
            report,
            evidence_paths=set(state.get("evidence_paths", [])),
            workspace_files=set(list_repository_files(deps.workspace)),
        )
        verified["stop_reason"] = state.get("stop_reason")
        deps.emit("report", {"findings": len(verified["findings"])})
        if deps.mode != "fix":
            return {"report": verified, "status": "completed", "report_attempts": attempts}

        replies = [
            ToolMessage(
                "Report received." if c["name"] == REPORT_TOOL_NAME else "Not executed.",
                tool_call_id=c["id"],
            )
            for c in last.tool_calls
        ]
        deps.emit("propose_started", {})
        return {
            "report": verified,
            "report_attempts": attempts,
            "phase": "propose",
            "messages": [*replies, HumanMessage(prompts.PROPOSE_INSTRUCTION)],
        }

    # --- patch proposal (fix mode) -------------------------------------------

    def finish_without_patch(reason: str) -> AgentState:
        deps.emit("patch_not_produced", {"reason": reason})
        return {"status": "completed", "stop_reason": reason}

    def propose_agent_node(state: AgentState) -> AgentState:
        if deps.is_cancelled():
            return {"status": "cancelled", "stop_reason": "cancelled"}
        if time.monotonic() >= deps.deadline:
            return finish_without_patch("time limit reached before a valid patch")
        if state.get("patch_iterations", 0) >= settings.agent_max_patch_iterations:
            return finish_without_patch("patch iteration limit reached")

        try:
            reply = deps.llm.invoke(_compact(state["messages"]), tools=propose_tools)
        except LLMError as exc:
            return fail(str(exc))

        if str(reply.content).strip():
            deps.emit("model_message", {"text": str(reply.content).strip()[:1_000]})
        update: AgentState = {
            "messages": [reply],
            "patch_iterations": state.get("patch_iterations", 0) + 1,
            "usage": _add_usage(state.get("usage"), reply),
        }
        if not reply.tool_calls:
            update["messages"] = [reply, HumanMessage(prompts.PATCH_NUDGE)]
        return update

    def validate_patch_node(state: AgentState) -> AgentState:
        last = state["messages"][-1]
        calls = getattr(last, "tool_calls", [])
        call = next(c for c in calls if c["name"] == PATCH_TOOL_NAME)
        attempts = state.get("patch_attempts", 0) + 1
        raw = call.get("args", {})

        try:
            submission = PatchSubmission.model_validate(raw)
        except ValidationError as exc:
            errors = [
                f"{'.'.join(str(p) for p in e['loc']) or 'patch'}: {e['msg']}"
                for e in exc.errors()[:5]
            ]
            submission = None
            validation = None
        else:
            validation = validate_patch(deps.workspace, submission)
            errors = validation.errors

        if validation is not None and validation.ok:
            evidence = set(state.get("evidence_paths", []))
            for change in validation.files:
                if change.change == "modified" and change.path not in evidence:
                    validation.warnings.append(
                        f"{change.path} was edited but not read by the agent in this run."
                    )
            patch = {
                "summary": submission.summary,  # type: ignore[union-attr]
                "edits": [edit.model_dump() for edit in submission.edits],  # type: ignore[union-attr]
                "status": "validated",
                "validation": validation.to_dict(),
                "diff": validation.diff,
                "diff_sha256": validation.diff_sha256,
                "base_fingerprint": validation.base_fingerprint,
            }
            deps.emit(
                "patch_validated",
                {
                    "ok": True,
                    "files": [f.path for f in validation.files],
                    "warnings": validation.warnings,
                    "attempt": attempts,
                },
            )
            return {"patch": patch, "patch_attempts": attempts, "status": "completed"}

        deps.emit("patch_validated", {"ok": False, "errors": errors[:5], "attempt": attempts})
        if attempts >= settings.agent_max_patch_attempts:
            edits = raw.get("edits") if isinstance(raw, dict) else None
            patch = {
                "summary": str(raw.get("summary", "(invalid submission)"))[:2_000]
                if isinstance(raw, dict)
                else "(invalid submission)",
                "edits": edits if isinstance(edits, list) else [],
                "status": "invalid",
                "validation": {"ok": False, "errors": errors, "warnings": [], "files": []},
                "diff": "",
                "diff_sha256": "",
                "base_fingerprint": "",
            }
            return {
                "patch": patch,
                "patch_attempts": attempts,
                "status": "completed",
                "stop_reason": "no valid patch after the maximum number of attempts",
            }

        feedback = (
            "Error: the patch was rejected and NOT recorded. Fix these problems and call "
            "submit_patch again:\n- " + "\n- ".join(errors)
        )
        replies = [
            ToolMessage(
                feedback if c["name"] == PATCH_TOOL_NAME else "Not executed.", tool_call_id=c["id"]
            )
            for c in calls
        ]
        return {"messages": replies, "patch_attempts": attempts}

    def cancelled_node(state: AgentState) -> AgentState:
        deps.emit("cancelled", {})
        return {"status": "cancelled", "stop_reason": "cancelled"}

    # --- routing -------------------------------------------------------------

    def after_plan(state: AgentState) -> str:
        return END if state.get("status") != "running" else "agent"

    def after_agent(state: AgentState) -> str:
        if state.get("status") == "cancelled":
            return "cancelled"
        if state.get("status") != "running":
            return END
        if state.get("stop_reason"):
            return "summarize"
        last = state["messages"][-1]
        calls = getattr(last, "tool_calls", [])
        if any(c["name"] == REPORT_TOOL_NAME for c in calls):
            return "finalize"
        return "tools" if calls else "summarize"

    def after_tools(state: AgentState) -> str:
        if deps.is_cancelled():
            return "cancelled"
        if state.get("phase") == "propose":
            return "propose_agent"
        return "agent"  # agent_node re-checks limits and routes to summarize

    def after_summarize(state: AgentState) -> str:
        return END if state.get("status") != "running" else "finalize"

    def after_finalize(state: AgentState) -> str:
        if state.get("status") != "running":
            return END
        if state.get("phase") == "propose":
            return "propose_agent"
        return "summarize"  # one retry after an invalid report

    def after_propose_agent(state: AgentState) -> str:
        if state.get("status") == "cancelled":
            return "cancelled"
        if state.get("status") != "running":
            return END
        last = state["messages"][-1]
        calls = getattr(last, "tool_calls", [])
        if any(c["name"] == PATCH_TOOL_NAME for c in calls):
            return "validate_patch"
        return "tools" if calls else "propose_agent"

    def after_validate(state: AgentState) -> str:
        return END if state.get("status") != "running" else "propose_agent"

    graph = StateGraph(AgentState)
    graph.add_node("plan", plan_node)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tools_node)
    graph.add_node("summarize", summarize_node)
    graph.add_node("finalize", finalize_node)
    graph.add_node("cancelled", cancelled_node)
    graph.add_node("propose_agent", propose_agent_node)
    graph.add_node("validate_patch", validate_patch_node)

    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", after_plan, ["agent", END])
    graph.add_conditional_edges(
        "agent", after_agent, ["tools", "finalize", "summarize", "cancelled", END]
    )
    graph.add_conditional_edges("tools", after_tools, ["agent", "propose_agent", "cancelled"])
    graph.add_conditional_edges("summarize", after_summarize, ["finalize", END])
    graph.add_conditional_edges("finalize", after_finalize, ["summarize", "propose_agent", END])
    graph.add_conditional_edges(
        "propose_agent",
        after_propose_agent,
        ["validate_patch", "tools", "propose_agent", "cancelled", END],
    )
    graph.add_conditional_edges("validate_patch", after_validate, ["propose_agent", END])
    graph.add_edge("cancelled", END)
    return graph.compile()


def _safe_args(args: Any) -> dict[str, Any]:
    if not isinstance(args, dict):
        return {"_invalid": str(type(args).__name__)}
    return {
        str(k)[:50]: (str(v)[:200] if not isinstance(v, int | bool) else v)
        for k, v in list(args.items())[:10]
    }


def run_investigation(
    task: str,
    deps: AgentDeps,
) -> AgentState:
    """Run the agent to completion and return the final state."""
    graph = build_graph(deps)
    initial: AgentState = {
        "task": task,
        "messages": [],
        "iterations": 0,
        "tool_calls": 0,
        "evidence_paths": [],
        "report_attempts": 0,
        "status": "running",
        "stop_reason": None,
        "report": None,
        "error": None,
        "usage": {"input_tokens": 0, "output_tokens": 0, "llm_calls": 0},
        "phase": "investigate",
        "patch_iterations": 0,
        "patch_attempts": 0,
        "patch": None,
    }
    recursion_limit = (
        deps.settings.agent_max_iterations + deps.settings.agent_max_patch_iterations
    ) * 3 + 30
    try:
        return graph.invoke(initial, config={"recursion_limit": recursion_limit})
    except Exception as exc:  # noqa: BLE001 - last-resort guard; details stay server-side
        deps.emit("error", {"message": f"Agent crashed: {type(exc).__name__}"})
        return {**initial, "status": "failed", "error": f"Agent crashed: {type(exc).__name__}"}
