import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status

from app.config import get_settings
from app.core.zip_import import ArchiveValidationError, extract_archive, validate_archive
from app.schemas.workspace import (
    CodeSearchResponse,
    WorkspaceCreateResponse,
    WorkspaceFileResponse,
    WorkspaceFilesResponse,
    WorkspaceInfoResponse,
)
from app.services.repository_service import (
    list_repository_files,
    read_repository_file_lines,
    search_repository_code,
)
from app.services.run_service import run_manager
from app.services.workspace_service import (
    InvalidWorkspaceIdError,
    WorkspaceNotFoundError,
    cleanup_expired_workspaces,
    create_workspace,
    delete_workspace,
    get_workspace_info,
    resolve_workspace,
)

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


@router.post(
    "",
    response_model=WorkspaceCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_workspace_endpoint() -> WorkspaceCreateResponse:
    cleanup_expired_workspaces(is_busy=run_manager.has_active_run)

    try:
        workspace_id, _ = create_workspace()
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not create workspace.",
        ) from exc

    return WorkspaceCreateResponse(
        workspace_id=workspace_id,
        status="created",
    )


@router.post(
    "/upload",
    response_model=WorkspaceCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_workspace(file: Annotated[UploadFile, File()]) -> WorkspaceCreateResponse:
    settings = get_settings()
    workspace_id: str | None = None
    workspace_path = None

    try:
        if not file.filename or not file.filename.lower().endswith(".zip"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Upload a ZIP file.",
            )

        file.file.seek(0, 2)
        upload_size = file.file.tell()
        file.file.seek(0)

        max_bytes = settings.max_upload_size_mb * 1024 * 1024
        if upload_size == 0 or upload_size > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="The uploaded file is empty or exceeds the size limit.",
            )

        with ZipFile(file.file) as archive:
            entries = validate_archive(archive)
            cleanup_expired_workspaces(is_busy=run_manager.has_active_run)
            workspace_id, workspace_path = create_workspace()
            extract_archive(archive, entries, workspace_path)

    except HTTPException:
        raise
    except (BadZipFile, ArchiveValidationError) as exc:
        if workspace_path is not None:
            shutil.rmtree(workspace_path, ignore_errors=True)

        detail = (
            str(exc)
            if isinstance(exc, ArchiveValidationError)
            else "The uploaded ZIP file is invalid."
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detail,
        ) from exc
    except OSError as exc:
        if workspace_path is not None:
            shutil.rmtree(workspace_path, ignore_errors=True)

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not process the uploaded repository.",
        ) from exc
    finally:
        file.file.close()

    return WorkspaceCreateResponse(
        workspace_id=workspace_id,
        status="created",
    )


def get_workspace_path(workspace_id: str) -> Path:
    """Resolve and validate a workspace ID against the configured root."""
    try:
        return resolve_workspace(workspace_id)
    except InvalidWorkspaceIdError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid workspace ID.",
        ) from exc
    except WorkspaceNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found.",
        ) from exc


def _timestamp(value: float) -> datetime:
    return datetime.fromtimestamp(value, tz=UTC)


@router.get(
    "/{workspace_id}",
    response_model=WorkspaceInfoResponse,
)
def get_workspace_endpoint(workspace_id: str) -> WorkspaceInfoResponse:
    get_workspace_path(workspace_id)

    try:
        info = get_workspace_info(workspace_id)
    except WorkspaceNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found.",
        ) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not read workspace information.",
        ) from exc

    return WorkspaceInfoResponse(
        workspace_id=info.workspace_id,
        file_count=info.file_count,
        total_size_bytes=info.total_size_bytes,
        last_modified=_timestamp(info.last_modified),
        expires_at=_timestamp(info.expires_at),
    )


@router.delete(
    "/{workspace_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_workspace_endpoint(workspace_id: str) -> None:
    workspace_path = get_workspace_path(workspace_id)

    if run_manager.has_active_run(workspace_path.name):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Workspace has an active run. Cancel it first.",
        )

    try:
        delete_workspace(workspace_id)
    except WorkspaceNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found.",
        ) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not delete workspace.",
        ) from exc


@router.get(
    "/{workspace_id}/files",
    response_model=WorkspaceFilesResponse,
)
def list_workspace_files_endpoint(
    workspace_id: str,
) -> WorkspaceFilesResponse:
    workspace_path = get_workspace_path(workspace_id)

    try:
        files = list_repository_files(workspace_path)
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not list repository files.",
        ) from exc

    return WorkspaceFilesResponse(
        workspace_id=workspace_id,
        files=files,
        total=len(files),
    )


@router.get(
    "/{workspace_id}/file",
    response_model=WorkspaceFileResponse,
)
def read_workspace_file_endpoint(
    workspace_id: str,
    path: str = Query(..., min_length=1, max_length=1024),
    start_line: int | None = Query(None, ge=1),
    end_line: int | None = Query(None, ge=1),
) -> WorkspaceFileResponse:
    workspace_path = get_workspace_path(workspace_id)

    try:
        file_slice = read_repository_file_lines(
            workspace_path,
            path,
            start_line=start_line,
            end_line=end_line,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not read repository file.",
        ) from exc

    return WorkspaceFileResponse(
        workspace_id=workspace_id,
        path=path,
        content=file_slice.content,
        size_bytes=len(file_slice.content.encode("utf-8")),
        start_line=file_slice.start_line,
        end_line=file_slice.end_line,
        total_lines=file_slice.total_lines,
        redactions=file_slice.redactions,
    )


@router.get(
    "/{workspace_id}/search",
    response_model=CodeSearchResponse,
)
def search_workspace_code_endpoint(
    workspace_id: str,
    q: str = Query(..., min_length=1, max_length=500),
) -> CodeSearchResponse:
    workspace_path = get_workspace_path(workspace_id)

    try:
        results = search_repository_code(workspace_path, q)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not search repository code.",
        ) from exc

    return CodeSearchResponse(
        workspace_id=workspace_id,
        query=q,
        total=len(results),
        results=results,
    )

