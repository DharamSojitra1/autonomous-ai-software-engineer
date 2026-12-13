"""Loading and verification of the seeded-bug evaluation dataset in ``eval/``.

The evaluation repositories are small, project-authored fixtures. Running
their tests on the host is acceptable *only* because they are trusted project
files; user-supplied repositories must never be executed this way.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

EVAL_ROOT = Path(__file__).resolve().parents[3] / "eval"
TASKS_FILE = EVAL_ROOT / "tasks.json"
REPOS_DIR = EVAL_ROOT / "repos"


class SeededFix(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: str
    find: str
    replace: str


class EvalTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    repo: str
    task: str
    expected_files: list[str] = Field(min_length=1)
    fix: SeededFix
    test_command: list[str] = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)


def load_tasks(tasks_file: Path = TASKS_FILE) -> list[EvalTask]:
    data = json.loads(tasks_file.read_text(encoding="utf-8"))
    return [EvalTask.model_validate(item) for item in data["tasks"]]


def repo_path(task: EvalTask, repos_dir: Path = REPOS_DIR) -> Path:
    path = (repos_dir / task.repo).resolve()
    if not path.is_relative_to(repos_dir.resolve()) or not path.is_dir():
        raise FileNotFoundError(f"Evaluation repository not found: {task.repo}")
    return path


def apply_fix(task: EvalTask, repo_dir: Path) -> None:
    """Apply the known fix to a *copy* of an evaluation repository."""
    target = repo_dir / task.fix.file
    content = target.read_bytes().decode("utf-8")
    if content.count(task.fix.find) != 1:
        raise ValueError(f"{task.id}: fix text must occur exactly once in {task.fix.file}")
    target.write_bytes(content.replace(task.fix.find, task.fix.replace).encode("utf-8"))


def _run_tests(task: EvalTask, repo_dir: Path, timeout: int) -> int:
    command = list(task.test_command)
    if command[0] == "python":
        command[0] = sys.executable
    completed = subprocess.run(
        [*command, "-p", "no:cacheprovider"],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return completed.returncode


@dataclass(frozen=True)
class VerificationResult:
    task_id: str
    exit_code_before_fix: int
    exit_code_after_fix: int

    @property
    def ok(self) -> bool:
        # pytest exit code 1 = tests ran and some failed; 0 = all passed.
        return self.exit_code_before_fix == 1 and self.exit_code_after_fix == 0


def verify_task(
    task: EvalTask, repos_dir: Path = REPOS_DIR, timeout: int = 60
) -> VerificationResult:
    """Check that the task's tests fail on the seeded bug and pass after the known fix."""
    source = repo_path(task, repos_dir)
    with tempfile.TemporaryDirectory(prefix="eval-verify-") as tmp:
        work = Path(tmp) / task.repo
        shutil.copytree(source, work)
        before = _run_tests(task, work, timeout)
        apply_fix(task, work)
        after = _run_tests(task, work, timeout)
    return VerificationResult(task.id, before, after)
