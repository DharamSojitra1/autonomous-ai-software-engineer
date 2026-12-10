"""SQLite persistence for agent runs and their events (standard library only).

Each operation opens its own short-lived connection, which keeps access safe
from the background worker threads that execute runs.
"""

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import get_settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    task TEXT NOT NULL,
    status TEXT NOT NULL,
    model TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    report_json TEXT,
    error TEXT,
    stats_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_workspace ON runs(workspace_id);
CREATE TABLE IF NOT EXISTS run_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    type TEXT NOT NULL,
    data_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_run ON run_events(run_id, id);
"""

_initialized: set[Path] = set()
_init_lock = threading.Lock()


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _db_path() -> Path:
    return Path(get_settings().database_path)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = _db_path()
    with _init_lock:
        if path not in _initialized:
            path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(path)) as conn:
                conn.executescript(_SCHEMA)
            _initialized.add(path)

    with closing(sqlite3.connect(path, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:
            yield conn


def insert_run(run_id: str, workspace_id: str, task: str, model: str) -> None:
    stamp = now_iso()
    with connect() as conn:
        conn.execute(
            "INSERT INTO runs (id, workspace_id, task, status, model, created_at, updated_at)"
            " VALUES (?, ?, ?, 'queued', ?, ?, ?)",
            (run_id, workspace_id, task, model, stamp, stamp),
        )


def update_run(run_id: str, **fields: Any) -> None:
    allowed = {"status", "report", "error", "stats"}
    columns: list[str] = []
    values: list[Any] = []
    for key, value in fields.items():
        if key not in allowed:
            raise ValueError(f"Unknown run field: {key}")
        column = {"report": "report_json", "stats": "stats_json"}.get(key, key)
        if key in ("report", "stats"):
            value = None if value is None else json.dumps(value)
        columns.append(f"{column} = ?")
        values.append(value)
    columns.append("updated_at = ?")
    values.append(now_iso())
    with connect() as conn:
        conn.execute(f"UPDATE runs SET {', '.join(columns)} WHERE id = ?", (*values, run_id))


def _row_to_run(row: sqlite3.Row) -> dict[str, Any]:
    run = dict(row)
    run["report"] = json.loads(run.pop("report_json")) if run["report_json"] else None
    run["stats"] = json.loads(run.pop("stats_json")) if run["stats_json"] else None
    return run


def get_run(run_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    return _row_to_run(row) if row else None


def list_runs(workspace_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    query = "SELECT * FROM runs"
    params: tuple[Any, ...] = ()
    if workspace_id:
        query += " WHERE workspace_id = ?"
        params = (workspace_id,)
    query += " ORDER BY created_at DESC LIMIT ?"
    with connect() as conn:
        rows = conn.execute(query, (*params, limit)).fetchall()
    return [_row_to_run(row) for row in rows]


def insert_event(run_id: str, event_type: str, data: dict[str, Any]) -> int:
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO run_events (run_id, type, data_json, created_at) VALUES (?, ?, ?, ?)",
            (run_id, event_type, json.dumps(data), now_iso()),
        )
        return int(cursor.lastrowid or 0)


def list_events(run_id: str, after_id: int = 0, limit: int = 500) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, type, data_json, created_at FROM run_events"
            " WHERE run_id = ? AND id > ? ORDER BY id LIMIT ?",
            (run_id, after_id, limit),
        ).fetchall()
    return [
        {"id": row["id"], "type": row["type"], "data": json.loads(row["data_json"]),
         "created_at": row["created_at"]}
        for row in rows
    ]


def fail_interrupted_runs() -> int:
    """Mark runs left queued/running by a previous process as failed."""
    with connect() as conn:
        cursor = conn.execute(
            "UPDATE runs SET status = 'failed', error = ?, updated_at = ?"
            " WHERE status IN ('queued', 'running')",
            ("The server restarted before this run finished.", now_iso()),
        )
        return cursor.rowcount
