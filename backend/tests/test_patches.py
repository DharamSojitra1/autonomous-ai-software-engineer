import hashlib
from pathlib import Path

import pytest

from app.config import get_settings
from app.patching.patches import (
    PatchSubmission,
    StalePatchError,
    apply_patch,
    is_test_path,
    validate_patch,
)

SOURCE = "def add(a, b):\n    return a - b\n\n\ndef sub(a, b):\n    return a - b\n"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "calc").mkdir()
    (tmp_path / "calc" / "ops.py").write_bytes(SOURCE.encode())
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ops.py").write_bytes(b"from calc.ops import add\n")
    return tmp_path


def snapshot(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def patch(*edits: tuple[str, str, str], summary: str = "fix") -> PatchSubmission:
    return PatchSubmission.model_validate(
        {
            "summary": summary,
            "edits": [{"path": p, "old_text": o, "new_text": n} for p, o, n in edits],
        }
    )


FIX = ("calc/ops.py", "def add(a, b):\n    return a - b", "def add(a, b):\n    return a + b")
TEST = (
    "tests/test_add.py",
    "",
    "from calc.ops import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
)


def test_valid_patch_produces_diff_and_does_not_touch_workspace(repo):
    before = snapshot(repo)

    result = validate_patch(repo, patch(FIX, TEST))

    assert result.ok, result.errors
    assert snapshot(repo) == before
    assert "-    return a - b" in result.diff and "+    return a + b" in result.diff
    assert "+++ b/tests/test_add.py" in result.diff and "--- /dev/null" in result.diff
    assert len(result.diff_sha256) == 64 and len(result.base_fingerprint) == 64
    assert [(f.path, f.change, f.is_test) for f in result.files] == [
        ("calc/ops.py", "modified", False),
        ("tests/test_add.py", "created", True),
    ]
    assert result.warnings == []


def test_diff_hash_is_deterministic(repo):
    assert (
        validate_patch(repo, patch(FIX)).diff_sha256 == validate_patch(repo, patch(FIX)).diff_sha256
    )


def test_warns_when_no_test_or_only_tests(repo):
    assert "does not add or change a test" in validate_patch(repo, patch(FIX)).warnings[0]
    assert any("only changes tests" in w for w in validate_patch(repo, patch(TEST)).warnings)


def test_sequential_edits_in_same_file(repo):
    result = validate_patch(
        repo,
        patch(
            FIX,
            ("calc/ops.py", "def sub(a, b):", "def subtract(a, b):"),
        ),
    )

    assert result.ok
    assert "+def subtract(a, b):" in result.diff


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (("calc/ops.py", "return a - b", "return a + b"), "matches 2 times"),
        (("calc/ops.py", "not in file", "x"), "was not found"),
        (("calc/ops.py", "    2|     return a - b", "x"), "line-number prefixes"),
        (("calc/ops.py", "def add", "def add"), "identical"),
        (("calc/missing.py", "x", "y"), "does not exist"),
        (("calc/ops.py", "", "new"), "already exists"),
        (("../outside.py", "", "x"), "Invalid repository path"),
        (("/etc/passwd", "", "x"), "invalid path"),
        (("C:/Windows/evil.py", "", "x"), "Invalid repository path"),
        (("calc\\ops.py", "a", "b"), "invalid path"),
        ((".git/config", "", "x"), "protected"),
        ((".env", "", "SECRET=1"), "protected"),
        (("config/.env.local", "", "x"), "protected"),
        (("node_modules/x.js", "", "x"), "protected"),
        (("calc/ops.py", "def add", "x\x00"), "NUL"),
        (("calc/ops.py", "def add", "KEY = '[REDACTED]'"), "redacted"),
    ],
)
def test_rejected_edits(repo, edit, message):
    before = snapshot(repo)

    result = validate_patch(repo, patch(edit))

    assert not result.ok
    assert message in " ".join(result.errors)
    assert result.diff == "" and result.diff_sha256 == ""
    assert snapshot(repo) == before


def test_binary_file_rejected(repo):
    (repo / "data.bin").write_bytes(b"\xff\xfe\x00\x01")

    result = validate_patch(repo, patch(("data.bin", "\x00", "x")))

    assert "binary" in result.errors[0]


def test_symlink_target_rejected(repo, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (outside / "x.py").write_text("a = 1\n", encoding="utf-8")
    try:
        (repo / "link").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not permitted on this system.")

    result = validate_patch(repo, patch(("link/x.py", "a = 1", "a = 2")))

    assert not result.ok
    assert (outside / "x.py").read_text(encoding="utf-8") == "a = 1\n"


def test_limits(repo, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "max_patch_files", 1)
    assert "Too many files" in validate_patch(repo, patch(FIX, TEST)).errors[0]

    monkeypatch.setattr(settings, "max_patch_files", 10)
    monkeypatch.setattr(settings, "max_patch_diff_chars", 50)
    assert "too large" in validate_patch(repo, patch(FIX, TEST)).errors[0]

    monkeypatch.setattr(settings, "max_patch_edits", 1)
    assert "Too many edits" in validate_patch(repo, patch(FIX, TEST)).errors[0]


def test_crlf_files_match_lf_edits(tmp_path):
    (tmp_path / "w.py").write_bytes(b"def f():\r\n    return 1\r\n")

    result = validate_patch(
        tmp_path, patch(("w.py", "def f():\n    return 1", "def f():\n    return 2"))
    )

    assert result.ok
    assert result.updated["w.py"] == "def f():\r\n    return 2\r\n"


def test_apply_writes_files(repo):
    validation = validate_patch(repo, patch(FIX, TEST))

    apply_patch(
        repo,
        patch(FIX, TEST),
        expected_diff_sha256=validation.diff_sha256,
        expected_fingerprint=validation.base_fingerprint,
    )

    assert "return a + b" in (repo / "calc" / "ops.py").read_text(encoding="utf-8")
    assert (repo / "tests" / "test_add.py").is_file()


def test_apply_refuses_when_file_changed(repo):
    validation = validate_patch(repo, patch(FIX))
    (repo / "calc" / "ops.py").write_bytes((SOURCE + "# edited\n").encode())

    with pytest.raises(StalePatchError):
        apply_patch(
            repo,
            patch(FIX),
            expected_diff_sha256=validation.diff_sha256,
            expected_fingerprint=validation.base_fingerprint,
        )

    assert "return a - b" in (repo / "calc" / "ops.py").read_text(encoding="utf-8")


def test_apply_refuses_wrong_hash(repo):
    validation = validate_patch(repo, patch(FIX))
    before = snapshot(repo)

    with pytest.raises(StalePatchError):
        apply_patch(
            repo,
            patch(FIX),
            expected_diff_sha256="0" * 64,
            expected_fingerprint=validation.base_fingerprint,
        )

    assert snapshot(repo) == before


def test_apply_rolls_back_on_write_failure(repo, monkeypatch):
    validation = validate_patch(repo, patch(FIX, TEST))
    before = snapshot(repo)
    import app.patching.patches as patches_module

    real_replace = patches_module.os.replace
    calls = {"n": 0}

    def failing_replace(src, dst):
        calls["n"] += 1
        if calls["n"] == 2:
            Path(src).unlink()
            raise OSError("disk full")
        return real_replace(src, dst)

    monkeypatch.setattr(patches_module.os, "replace", failing_replace)

    with pytest.raises(OSError):
        apply_patch(
            repo,
            patch(FIX, TEST),
            expected_diff_sha256=validation.diff_sha256,
            expected_fingerprint=validation.base_fingerprint,
        )

    assert snapshot(repo) == before


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("tests/test_a.py", True),
        ("pkg/test_a.py", True),
        ("pkg/a_test.py", True),
        ("test/helpers.py", True),
        ("pkg/contest.py", False),
        ("pkg/a.py", False),
    ],
)
def test_is_test_path(path, expected):
    assert is_test_path(path) is expected


def test_warns_when_existing_tests_are_modified(repo):
    edit = ("tests/test_ops.py", "from calc.ops import add\n", "from calc.ops import add, sub\n")

    result = validate_patch(repo, patch(FIX, edit))

    assert result.ok
    assert any("modifies existing tests (tests/test_ops.py)" in w for w in result.warnings)
