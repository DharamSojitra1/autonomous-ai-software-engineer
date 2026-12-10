from datetime import datetime

from pydantic import BaseModel, ConfigDict


class WorkspaceCreateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    status: str


class WorkspaceInfoResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    file_count: int
    total_size_bytes: int
    last_modified: datetime
    expires_at: datetime


class WorkspaceFilesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    files: list[str]
    total: int


class WorkspaceFileResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    path: str
    content: str
    size_bytes: int
    start_line: int
    end_line: int
    total_lines: int
    redactions: int


class CodeSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    line: int
    text: str


class CodeSearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    query: str
    total: int
    results: list[CodeSearchResult]
