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
    mode TEXT NOT NULL DEFAULT 'investigate',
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
CREATE TABLE IF NOT EXISTS patches (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    edits_json TEXT NOT NULL,
    validation_json TEXT NOT NULL,
    diff TEXT NOT NULL,
    diff_sha256 TEXT NOT NULL,
    base_fingerprint TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_patches_run ON patches(run_id);
CREATE TABLE IF NOT EXISTS patch_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patch_id TEXT NOT NULL REFERENCES patches(id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    result TEXT NOT NULL,
    diff_sha256 TEXT,
    base_fingerprint TEXT,
    actor TEXT NOT NULL,
    comment TEXT,
    detail TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_patch_audit_patch ON patch_audit(patch_id, id);
CREATE TABLE IF NOT EXISTS patch_test_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patch_id TEXT NOT NULL REFERENCES patches(id) ON DELETE CASCADE,
    phase TEXT NOT NULL,          -- 'before' (workspace as is) or 'after' (with the patch)
    diff_sha256 TEXT NOT NULL,    -- the diff that was tested
    ran INTEGER NOT NULL,         -- 0 when the sandbox was unavailable
    outcome TEXT,                 -- passed/failed/error/no_tests/timeout/ambiguous, or NULL
    result_json TEXT,
    output TEXT NOT NULL DEFAULT '',
    output_truncated INTEGER NOT NULL DEFAULT 0,
    reason TEXT,
    seconds REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_patch_test_runs_patch ON patch_test_runs(patch_id, id);
CREATE TABLE IF NOT EXISTS pull_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patch_id TEXT NOT NULL REFERENCES patches(id) ON DELETE CASCADE,
    owner TEXT NOT NULL,
    repo TEXT NOT NULL,
    base_branch TEXT NOT NULL,
    base_sha TEXT NOT NULL,
    branch TEXT NOT NULL,
    number INTEGER NOT NULL,
    url TEXT NOT NULL,
    draft INTEGER NOT NULL,
    actor TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pull_requests_patch ON pull_requests(patch_id, id);
"""

_initialized: set[Path] = set()
_init_lock = threading.Lock()


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _db_path() -> Path:
    return Path(get_settings().database_path)


def _migrate(conn: sqlite3.Connection) -> None:
    """Small additive migrations for databases created by earlier versions."""
    run_columns = {row[1] for row in conn.execute("PRAGMA table_info(runs)")}
    if "mode" not in run_columns:
        conn.execute("ALTER TABLE runs ADD COLUMN mode TEXT NOT NULL DEFAULT 'investigate'")
    conn.commit()


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = _db_path()
    with _init_lock:
        if path not in _initialized:
            path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(path)) as conn:
                conn.executescript(_SCHEMA)
                _migrate(conn)
            _initialized.add(path)

    with closing(sqlite3.connect(path, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:
            yield conn


def insert_run(
    run_id: str, workspace_id: str, task: str, model: str, mode: str = "investigate"
) -> None:
    stamp = now_iso()
    with connect() as conn:
        conn.execute(
            "INSERT INTO runs (id, workspace_id, task, mode, status, model, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, 'queued', ?, ?, ?)",
            (run_id, workspace_id, task, mode, model, stamp, stamp),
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


def count_runs() -> list[tuple[str, str, int]]:
    """(mode, status, count) for every stored run, for metrics."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT mode, status, COUNT(*) FROM runs GROUP BY mode, status"
        ).fetchall()
    return [(r[0], r[1], r[2]) for r in rows]


def count_patches() -> list[tuple[str, int]]:
    """(status, count) for every stored patch, for metrics."""
    with connect() as conn:
        rows = conn.execute("SELECT status, COUNT(*) FROM patches GROUP BY status").fetchall()
    return [(r[0], r[1]) for r in rows]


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
        {
            "id": row["id"],
            "type": row["type"],
            "data": json.loads(row["data_json"]),
            "created_at": row["created_at"],
        }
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


# --- Patches ---------------------------------------------------------------


def insert_patch(patch: dict[str, Any]) -> None:
    stamp = now_iso()
    with connect() as conn:
        conn.execute(
            "INSERT INTO patches (id, run_id, workspace_id, status, summary, edits_json,"
            " validation_json, diff, diff_sha256, base_fingerprint, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                patch["id"],
                patch["run_id"],
                patch["workspace_id"],
                patch["status"],
                patch["summary"],
                json.dumps(patch["edits"]),
                json.dumps(patch["validation"]),
                patch["diff"],
                patch["diff_sha256"],
                patch["base_fingerprint"],
                stamp,
                stamp,
            ),
        )


def _row_to_patch(row: sqlite3.Row) -> dict[str, Any]:
    patch = dict(row)
    patch["edits"] = json.loads(patch.pop("edits_json"))
    patch["validation"] = json.loads(patch.pop("validation_json"))
    return patch


def get_patch(patch_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM patches WHERE id = ?", (patch_id,)).fetchone()
    return _row_to_patch(row) if row else None


def list_patches(run_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM patches WHERE run_id = ? ORDER BY created_at", (run_id,)
        ).fetchall()
    return [_row_to_patch(row) for row in rows]


def update_patch(patch_id: str, *, status: str, validation: dict[str, Any] | None = None) -> None:
    with connect() as conn:
        if validation is None:
            conn.execute(
                "UPDATE patches SET status = ?, updated_at = ? WHERE id = ?",
                (status, now_iso(), patch_id),
            )
        else:
            conn.execute(
                "UPDATE patches SET status = ?, validation_json = ?, updated_at = ? WHERE id = ?",
                (status, json.dumps(validation), now_iso(), patch_id),
            )


def insert_patch_audit(
    patch_id: str,
    *,
    action: str,
    result: str,
    actor: str,
    diff_sha256: str | None = None,
    base_fingerprint: str | None = None,
    comment: str | None = None,
    detail: str | None = None,
) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO patch_audit (patch_id, action, result, diff_sha256, base_fingerprint,"
            " actor, comment, detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                patch_id,
                action,
                result,
                diff_sha256,
                base_fingerprint,
                actor,
                comment,
                detail,
                now_iso(),
            ),
        )


def insert_pull_request(
    patch_id: str,
    *,
    owner: str,
    repo: str,
    base_branch: str,
    base_sha: str,
    branch: str,
    number: int,
    url: str,
    draft: bool,
    actor: str,
) -> dict[str, Any]:
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO pull_requests (patch_id, owner, repo, base_branch, base_sha, branch, number,"
            " url, draft, actor, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                patch_id,
                owner,
                repo,
                base_branch,
                base_sha,
                branch,
                number,
                url,
                int(draft),
                actor,
                now_iso(),
            ),
        )
        row = conn.execute(
            "SELECT * FROM pull_requests WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    return _pull_request(row)


def list_pull_requests(patch_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM pull_requests WHERE patch_id = ? ORDER BY id", (patch_id,)
        ).fetchall()
    return [_pull_request(r) for r in rows]


def _pull_request(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["draft"] = bool(item["draft"])
    return item


def list_patch_audit(patch_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM patch_audit WHERE patch_id = ? ORDER BY id", (patch_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def insert_patch_test_run(
    patch_id: str, *, phase: str, diff_sha256: str, run: dict[str, Any]
) -> int:
    result = run.get("result")
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO patch_test_runs (patch_id, phase, diff_sha256, ran, outcome, result_json,"
            " output, output_truncated, reason, seconds, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                patch_id,
                phase,
                diff_sha256,
                int(bool(run.get("ran"))),
                result["outcome"] if result else None,
                json.dumps(result) if result else None,
                run.get("output", ""),
                int(bool(run.get("output_truncated"))),
                run.get("reason"),
                float(run.get("seconds", 0.0)),
                now_iso(),
            ),
        )
        return int(cursor.lastrowid or 0)


def list_patch_test_runs(patch_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM patch_test_runs WHERE patch_id = ? ORDER BY id", (patch_id,)
        ).fetchall()
    runs = []
    for row in rows:
        item = dict(row)
        item["ran"] = bool(item["ran"])
        item["output_truncated"] = bool(item["output_truncated"])
        raw = item.pop("result_json")
        item["result"] = json.loads(raw) if raw else None
        runs.append(item)
    return runs
