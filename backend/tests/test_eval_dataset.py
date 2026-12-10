import pytest

from app.evaluation.dataset import load_tasks, repo_path, verify_task

TASKS = load_tasks()


def test_dataset_has_ten_unique_tasks():
    assert len(TASKS) == 10
    assert len({task.id for task in TASKS}) == 10
    assert any("prompt-injection" in task.tags for task in TASKS)


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_expected_files_exist_and_answers_are_not_in_repo(task):
    root = repo_path(task)
    for relative in task.expected_files:
        assert (root / relative).is_file()
    # The answer key lives in eval/tasks.json, outside the repository the agent sees.
    assert not (root / "tasks.json").exists()


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_seeded_bug_fails_before_and_passes_after_fix(task):
    result = verify_task(task)

    assert result.exit_code_before_fix == 1, "tests should fail on the seeded bug"
    assert result.exit_code_after_fix == 0, "tests should pass after the known fix"
