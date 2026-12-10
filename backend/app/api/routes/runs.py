import asyncio
import json
import time
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from app.agent.llm import LLMNotConfiguredError
from app.config import get_settings
from app.db import database
from app.schemas.run import RunCreateRequest, RunEventsResponse, RunResponse
from app.services.run_service import TERMINAL_STATUSES, RunNotFoundError, run_manager
from app.services.workspace_service import InvalidWorkspaceIdError, WorkspaceNotFoundError

router = APIRouter(prefix="/runs", tags=["Runs"])

SSE_POLL_SECONDS = 0.5
SSE_HEARTBEAT_SECONDS = 15.0


def _get_run_or_404(run_id: str) -> dict:
    try:
        return run_manager.get_run(run_id)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.") from exc


@router.post("", response_model=RunResponse, status_code=status.HTTP_202_ACCEPTED)
def create_run_endpoint(body: RunCreateRequest) -> RunResponse:
    try:
        task = body.validated_task()
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    try:
        run = run_manager.create_run(body.workspace_id, task, body.mode)
    except InvalidWorkspaceIdError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid workspace ID."
        ) from exc
    except WorkspaceNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found."
        ) from exc
    except LLMNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    return RunResponse.model_validate(run)


@router.get("", response_model=list[RunResponse])
def list_runs_endpoint(
    workspace_id: str | None = Query(None, max_length=64),
    limit: int = Query(50, ge=1, le=200),
) -> list[RunResponse]:
    return [RunResponse.model_validate(run) for run in database.list_runs(workspace_id, limit)]


@router.get("/{run_id}", response_model=RunResponse)
def get_run_endpoint(run_id: str) -> RunResponse:
    return RunResponse.model_validate(_get_run_or_404(run_id))


@router.post("/{run_id}/cancel", response_model=RunResponse, status_code=status.HTTP_202_ACCEPTED)
def cancel_run_endpoint(run_id: str) -> RunResponse:
    _get_run_or_404(run_id)
    return RunResponse.model_validate(run_manager.cancel_run(run_id))


@router.get("/{run_id}/events", response_model=RunEventsResponse)
def list_run_events_endpoint(
    run_id: str,
    after: int = Query(0, ge=0),
    limit: int = Query(500, ge=1, le=1000),
) -> RunEventsResponse:
    run = _get_run_or_404(run_id)
    return RunEventsResponse(
        run_id=run_id,
        status=run["status"],
        events=database.list_events(run_id, after, limit),
    )


def _sse(event_id: int | None, event_type: str, data: dict) -> str:
    prefix = f"id: {event_id}\n" if event_id is not None else ""
    return f"{prefix}event: {event_type}\ndata: {json.dumps(data)}\n\n"


@router.get("/{run_id}/stream")
async def stream_run_events_endpoint(run_id: str, request: Request) -> StreamingResponse:
    """Server-Sent Events: replays stored events, then follows new ones until the run ends."""
    _get_run_or_404(run_id)
    last_event_id = request.headers.get("last-event-id", "0")
    after = int(last_event_id) if last_event_id.isdigit() else 0
    max_seconds = get_settings().agent_timeout_seconds + 120

    async def generate() -> AsyncIterator[str]:
        nonlocal after
        started = last_beat = time.monotonic()
        while True:
            if await request.is_disconnected():
                return
            events = await asyncio.to_thread(database.list_events, run_id, after, 200)
            for event in events:
                after = event["id"]
                yield _sse(event["id"], event["type"], event["data"])
            run = await asyncio.to_thread(database.get_run, run_id)
            if run is None or (run["status"] in TERMINAL_STATUSES and not events):
                yield _sse(None, "end", {"status": run["status"] if run else "missing"})
                return
            now = time.monotonic()
            if now - started > max_seconds:
                yield _sse(None, "end", {"status": "stream_timeout"})
                return
            if now - last_beat > SSE_HEARTBEAT_SECONDS:
                last_beat = now
                yield ": keep-alive\n\n"
            await asyncio.sleep(SSE_POLL_SECONDS)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
