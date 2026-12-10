from pathlib import Path

from app.services.repository_service import FileSlice, read_repository_file_lines


def read_file(
    workspace_path: Path,
    relative_path: str,
    *,
    start_line: int | None = None,
    end_line: int | None = None,
) -> FileSlice:
    """Read a UTF-8 file (optionally a 1-based inclusive line range) with secrets redacted."""
    return read_repository_file_lines(
        workspace_path,
        relative_path,
        start_line=start_line,
        end_line=end_line,
    )
