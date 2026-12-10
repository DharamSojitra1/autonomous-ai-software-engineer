import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from app.config import get_settings
from app.services.repository_service import list_repository_files


class InvalidWorkspaceIdError(ValueError):
    """Raised when a workspace ID is not a valid UUID."""


class WorkspaceNotFoundError(LookupError):
    """Raised when a workspace does not exist."""


@dataclass(frozen=True)
class WorkspaceInfo:
    workspace_id: str
    file_count: int
    total_size_bytes: int
    last_modified: float
    expires_at: float


def create_workspace() -> tuple[str, Path]:
    """Create an isolated directory for a repository workspace."""
    settings = get_settings()
    workspace_id = str(uuid4())
    workspace_path = settings.workspace_root / workspace_id

    workspace_path.mkdir(parents=True, exist_ok=False)

    return workspace_id, workspace_path


def _canonical_workspace_id(workspace_id: str) -> str:
    try:
        return str(UUID(workspace_id))
    except (ValueError, AttributeError, TypeError) as exc:
        raise InvalidWorkspaceIdError("Invalid workspace ID.") from exc


def resolve_workspace(workspace_id: str) -> Path:
    """Return the directory for an existing workspace, validated under the root."""
    canonical_id = _canonical_workspace_id(workspace_id)
    root = get_settings().workspace_root.resolve()
    candidate = root / canonical_id

    if candidate.is_symlink() or getattr(candidate, "is_junction", lambda: False)():
        raise WorkspaceNotFoundError("Workspace not found.")

    workspace_path = candidate.resolve()

    if workspace_path.parent != root or not workspace_path.is_dir():
        raise WorkspaceNotFoundError("Workspace not found.")

    return workspace_path


def get_workspace_info(workspace_id: str) -> WorkspaceInfo:
    """Summarise a workspace using the same file filters as the read-only tools."""
    workspace_path = resolve_workspace(workspace_id)
    files = list_repository_files(workspace_path)

    total_size = 0
    for relative in files:
        try:
            total_size += (workspace_path / relative).stat().st_size
        except OSError:
            continue

    last_modified = workspace_path.stat().st_mtime
    ttl_seconds = get_settings().workspace_ttl_hours * 3600

    return WorkspaceInfo(
        workspace_id=workspace_path.name,
        file_count=len(files),
        total_size_bytes=total_size,
        last_modified=last_modified,
        expires_at=last_modified + ttl_seconds,
    )


def delete_workspace(workspace_id: str) -> None:
    """Delete a workspace directory and everything in it."""
    workspace_path = resolve_workspace(workspace_id)
    shutil.rmtree(workspace_path)


def cleanup_expired_workspaces(
    now: float | None = None, is_busy: Callable[[str], bool] | None = None
) -> list[str]:
    """Delete workspaces older than the configured TTL.

    Only real directories directly under the workspace root whose names are
    canonical UUIDs are considered; anything else is left untouched. Workspaces
    for which ``is_busy`` returns true (for example, a run is in progress) are
    kept. Returns the IDs that were deleted.
    """
    settings = get_settings()
    root = settings.workspace_root

    if settings.workspace_ttl_hours <= 0 or not root.is_dir():
        return []

    cutoff = (time.time() if now is None else now) - settings.workspace_ttl_hours * 3600
    deleted: list[str] = []

    for entry in root.iterdir():
        try:
            # Never follow links (or Windows junctions) out of the workspace root.
            is_junction = getattr(entry, "is_junction", lambda: False)()
            if entry.is_symlink() or is_junction or not entry.is_dir():
                continue

            if _canonical_workspace_id(entry.name) != entry.name:
                continue

            if entry.stat().st_mtime >= cutoff:
                continue

            if is_busy is not None and is_busy(entry.name):
                continue

            shutil.rmtree(entry)
            deleted.append(entry.name)
        except (InvalidWorkspaceIdError, OSError):
            continue

    return deleted
