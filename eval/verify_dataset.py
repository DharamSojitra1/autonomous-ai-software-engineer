"""Check that every seeded bug fails its tests before the known fix and passes after.

Usage (from the repository root):

    backend/.venv/Scripts/python.exe eval/verify_dataset.py

The evaluation repositories are trusted, project-authored fixtures, so their
tests are run directly. Never use this for user-supplied repositories.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.evaluation.dataset import load_tasks, verify_task


def main() -> int:
    failures = 0
    for task in load_tasks():
        result = verify_task(task)
        status = "OK  " if result.ok else "FAIL"
        failures += not result.ok
        print(
            f"{status} {task.id:<22} before fix exit={result.exit_code_before_fix} "
            f"after fix exit={result.exit_code_after_fix}"
        )
    print(f"\n{failures} problem(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
