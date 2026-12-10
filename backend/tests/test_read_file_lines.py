from pathlib import Path

import pytest

from app.services.repository_service import read_repository_file_lines
from app.tools.read_file import read_file


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "main.py").write_text("one\ntwo\nthree\nfour\n", encoding="utf-8")
    return tmp_path


def test_reads_whole_file_by_default(repo: Path):
    result = read_repository_file_lines(repo, "main.py")

    assert result.content == "one\ntwo\nthree\nfour\n"
    assert (result.start_line, result.end_line, result.total_lines) == (1, 4, 4)


def test_reads_inclusive_line_range(repo: Path):
    result = read_repository_file_lines(repo, "main.py", start_line=2, end_line=3)

    assert result.content == "two\nthree\n"
    assert (result.start_line, result.end_line) == (2, 3)


def test_end_line_is_clamped_to_file_length(repo: Path):
    result = read_repository_file_lines(repo, "main.py", start_line=3, end_line=100)

    assert result.content == "three\nfour\n"
    assert result.end_line == 4


def test_open_ended_range(repo: Path):
    assert read_repository_file_lines(repo, "main.py", start_line=4).content == "four\n"
    assert read_repository_file_lines(repo, "main.py", end_line=1).content == "one\n"


@pytest.mark.parametrize(
    ("start", "end", "message"),
    [
        (0, None, "start_line"),
        (None, 0, "end_line"),
        (3, 2, "less than"),
        (5, None, "beyond"),
    ],
)
def test_invalid_ranges_rejected(repo: Path, start, end, message):
    with pytest.raises(ValueError, match=message):
        read_repository_file_lines(repo, "main.py", start_line=start, end_line=end)


def test_empty_file(tmp_path: Path):
    (tmp_path / "empty.py").write_text("", encoding="utf-8")

    result = read_repository_file_lines(tmp_path, "empty.py")

    assert result.content == ""
    assert result.total_lines == 0

    with pytest.raises(ValueError, match="beyond"):
        read_repository_file_lines(tmp_path, "empty.py", start_line=2)


def test_read_file_tool_supports_ranges(repo: Path):
    assert read_file(repo, "main.py", start_line=2, end_line=2).content == "two\n"
