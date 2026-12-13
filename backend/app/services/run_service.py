"""Creates, executes, cancels and reports on investigation runs.

Runs execute in a small background thread pool. Every agent event is stored in
SQLite so the API can replay or stream progress, and the final report, error
and statistics are saved with the run.
"""

import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any
from uuid import uuid4

from app.agent.graph import AgentDeps, run_investigation
from app.agent.llm import ChatModel, LLMNotConfiguredError, create_chat_model
from app.config import get_settings
from app.db import database
from app.services.patch_test_service import run_patch_tests
from app.services.workspace_service import resolve_workspace

logger = logging.getLogger(__name__)
TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled"})


class RunNotFoundError(LookupError):
    pass


class RunManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._executor: ThreadPoolExecutor | None = None
        self._cancel_flags: dict[str, threading.Event] = {}
        self._futures: dict[str, Future[None]] = {}
        self._active_workspaces: dict[str, str] = {}

    def _pool(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=max(1, get_settings().agent_max_parallel_runs),
                    thread_name_prefix="agent-run",
                )
            return self._executor

    # --- public API ------------------------------------------------------

    def create_run(self, workspace_id: str, task: str, mode: str = "investigate") -> dict[str, Any]:
        """Validate inputs, persist the run, and start it in the background.

        Raises InvalidWorkspaceIdError / WorkspaceNotFoundError for bad
        workspaces and LLMNotConfiguredError when no model is available.
        """
        workspace_path = resolve_workspace(workspace_id)
        llm = create_chat_model()  # fail fast if the provider is not configured

        run_id = str(uuid4())
        canonical_workspace = workspace_path.name
        database.insert_run(run_id, canonical_workspace, task, llm.model_name, mode)
        database.insert_event(run_id, "run_created", {"model": llm.model_name, "mode": mode})

        cancel_flag = threading.Event()
        with self._lock:
            self._cancel_flags[run_id] = cancel_flag
            self._active_workspaces[run_id] = canonical_workspace
        self._futures[run_id] = self._pool().submit(
            self._execute, run_id, task, workspace_path, llm, cancel_flag, mode, canonical_workspace
        )
        return self.get_run(run_id)

    def get_run(self, run_id: str) -> dict[str, Any]:
        run = database.get_run(run_id)
        if run is None:
            raise RunNotFoundError(run_id)
        return run

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        run = self.get_run(run_id)
        if run["status"] in TERMINAL_STATUSES:
            return run
        with self._lock:
            flag = self._cancel_flags.get(run_id)
        if flag is not None:
            flag.set()
            database.insert_event(run_id, "cancel_requested", {})
        return self.get_run(run_id)

    def has_active_run(self, workspace_id: str) -> bool:
        with self._lock:
            return workspace_id in self._active_workspaces.values()

    def wait(self, run_id: str, timeout: float = 30.0) -> dict[str, Any]:
        """Block until a run finishes (used by tests and the eval harness)."""
        future = self._futures.get(run_id)
        if future is not None:
            future.result(timeout=timeout)
        return self.get_run(run_id)

    def shutdown(self) -> None:
        with self._lock:
            for flag in self._cancel_flags.values():
                flag.set()
            executor, self._executor = self._executor, None
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=True)

    # --- worker ----------------------------------------------------------

    def _execute(
        self,
        run_id: str,
        task: str,
        workspace_path,
        llm: ChatModel,
        cancel_flag: threading.Event,
        mode: str = "investigate",
        workspace_id: str = "",
    ) -> None:
        started = time.monotonic()
        try:
            if cancel_flag.is_set():
                database.update_run(run_id, status="cancelled")
                database.insert_event(run_id, "run_finished", {"status": "cancelled"})
                return

            database.update_run(run_id, status="running")
            database.insert_event(run_id, "run_started", {})

            def emit(event_type: str, data: dict[str, Any]) -> None:
                database.insert_event(run_id, event_type, data)

            state = run_investigation(
                task,
                AgentDeps(
                    llm=llm,
                    workspace=workspace_path,
                    settings=get_settings(),
                    emit=emit,
                    is_cancelled=cancel_flag.is_set,
                    mode=mode,  # type: ignore[arg-type]
                ),
            )
            status = state.get("status", "failed")
            if status == "running":  # graph ended without a terminal decision
                status, state["error"] = "failed", "The agent stopped unexpectedly."

            stats = {
                **(state.get("usage") or {}),
                "iterations": state.get("iterations", 0),
                "tool_calls": state.get("tool_calls", 0),
                "duration_seconds": round(time.monotonic() - started, 3),
                "stop_reason": state.get("stop_reason"),
                "files_examined": state.get("evidence_paths", []),
                # Count only: the rejected content is kept out of run records.
                "tool_call_rejections": len(getattr(llm, "tool_call_rejections", [])),
            }
            patch = state.get("patch")
            if patch and status == "completed":
                patch_id = str(uuid4())
                database.insert_patch(
                    {**patch, "id": patch_id, "run_id": run_id, "workspace_id": workspace_id}
                )
                stats["patch_id"] = patch_id
                stats["patch_status"] = patch["status"]
                database.insert_event(
                    run_id, "patch_proposed", {"patch_id": patch_id, "status": patch["status"]}
                )
                if (
                    patch["status"] == "validated"
                    and get_settings().sandbox_run_patch_tests
                    and not cancel_flag.is_set()
                ):
                    try:
                        tests = run_patch_tests(patch_id, emit=emit)
                        stats["tests"] = {r["phase"]: r["outcome"] or "not run" for r in tests}
                    except Exception as exc:  # noqa: BLE001 - tests are evidence; never fail the run
                        logger.warning("Patch tests could not run: %s", type(exc).__name__)
                        emit("tests_finished", {"patch_id": patch_id, "error": str(exc)[:300]})
            database.update_run(
                run_id,
                status=status,
                report=state.get("report"),
                error=state.get("error"),
                stats=stats,
            )
            database.insert_event(run_id, "run_finished", {"status": status})
        except Exception as exc:  # noqa: BLE001 - never leave a run stuck in "running"
            database.update_run(
                run_id, status="failed", error=f"Internal error: {type(exc).__name__}"
            )
            database.insert_event(run_id, "run_finished", {"status": "failed"})
        finally:
            with self._lock:
                self._cancel_flags.pop(run_id, None)
                self._active_workspaces.pop(run_id, None)


run_manager = RunManager()

__all__ = [
    "TERMINAL_STATUSES",
    "LLMNotConfiguredError",
    "RunManager",
    "RunNotFoundError",
    "run_manager",
]
