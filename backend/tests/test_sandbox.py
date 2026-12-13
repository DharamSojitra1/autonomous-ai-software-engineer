"""Sandbox policy, result parsing and container configuration.

Most tests need no Docker. Tests marked `docker` run real containers and are
skipped unless Docker and the sandbox image are available.
"""

import io
import shutil
from pathlib import Path

import pytest

from app.config import get_settings
from app.sandbox import runner
from app.sandbox.parsers import interpret, parse_junit
from app.sandbox.policy import ENTRYPOINT, JUNIT_PATH, PolicyError, build_pytest_command
from app.sandbox.runner import (
    _CappedReader,
    build_docker_argv,
    docker_unavailable_reason,
    prepare_copy,
    run_tests,
)

# --- Policy ------------------------------------------------------------------


def test_default_command():
    argv = build_pytest_command().argv

    assert argv[:2] == ("python", ENTRYPOINT)
    assert "-p" in argv and "no:cacheprovider" in argv
    assert f"--junitxml={JUNIT_PATH}" in argv
    assert argv[-1] == "--"  # targets can never be read as options


def test_targets_and_flags_allowed():
    argv = build_pytest_command(
        ["tests/test_a.py::test_x[1-2]", "tests"], ["-x", "--tb=short"]
    ).argv

    assert argv[-2:] == ("tests/test_a.py::test_x[1-2]", "tests")
    assert "-x" in argv


@pytest.mark.parametrize(
    "target",
    [
        "../outside",
        "/etc/passwd",
        "-p evil",
        "--rootdir=/",
        "tests; rm -rf /",
        "tests/$(whoami)",
        "tests\\a.py",
        "a" * 400,
        "",
    ],
)
def test_bad_targets_rejected(target):
    with pytest.raises(PolicyError):
        build_pytest_command([target])


@pytest.mark.parametrize(
    "flag", ["-p", "--pdb", "-o", "--rootdir=/", "--import-mode=append", "-c", "--confcutdir=/"]
)
def test_unknown_flags_rejected(flag):
    with pytest.raises(PolicyError):
        build_pytest_command(flags=[flag])


def test_too_many_targets():
    with pytest.raises(PolicyError):
        build_pytest_command([f"t{i}.py" for i in range(51)])


# --- Result parsing ------------------------------------------------------------

JUNIT_MIXED = b"""<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="4">
  <testcase classname="tests.test_a" name="test_ok"/>
  <testcase classname="tests.test_a" name="test_bad"><failure message="assert 1 == 2">trace</failure></testcase>
  <testcase classname="tests.test_a" name="test_skip"><skipped message="later"/></testcase>
  <testcase classname="tests.test_b" name="test_err"><error message="fixture broke"/></testcase>
</testsuite></testsuites>"""

JUNIT_PASS = (
    b'<testsuite><testcase classname="t" name="a"/><testcase classname="t" name="b"/></testsuite>'
)


def test_parse_junit_counts():
    counts, failures = parse_junit(JUNIT_MIXED)

    assert (counts.total, counts.passed, counts.failed, counts.errors, counts.skipped) == (
        4,
        1,
        1,
        1,
        1,
    )
    assert failures[0] == {
        "test": "tests.test_a::test_bad",
        "kind": "failed",
        "message": "assert 1 == 2",
    }
    assert failures[1]["kind"] == "error"


@pytest.mark.parametrize(
    ("exit_code", "junit", "outcome"),
    [
        (0, JUNIT_PASS, "passed"),
        (1, JUNIT_MIXED, "failed"),
        (5, None, "no_tests"),
        (2, None, "error"),
        (4, None, "error"),
        # Disagreements are never reported as a pass.
        (0, JUNIT_MIXED, "ambiguous"),
        (1, JUNIT_PASS, "ambiguous"),
        (0, None, "ambiguous"),
        (0, b"<not xml", "ambiguous"),
        (0, b"", "ambiguous"),
        (0, b"<html/>", "ambiguous"),
        (0, b"<testsuite/>", "ambiguous"),  # exit 0 but zero tests passed
        (137, JUNIT_PASS, "ambiguous"),  # killed (for example out of memory)
    ],
)
def test_interpret(exit_code, junit, outcome):
    assert interpret(exit_code, junit).outcome == outcome


def test_timeout_wins():
    result = interpret(None, JUNIT_PASS, timed_out=True)

    assert result.outcome == "timeout"


def test_entity_expansion_rejected():
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE t [<!ENTITY a "aaaaaaaaaa">'
        + b"".join(
            f'<!ENTITY a{i} "{"&a;" * 10 if i == 0 else f"&a{i - 1};" * 10}">'.encode()
            for i in range(9)
        )
        + b']><testsuite><testcase name="&a8;"/></testsuite>'
    )

    assert interpret(0, bomb).outcome == "ambiguous"


def test_oversized_report_rejected():
    assert interpret(0, b"<testsuite>" + b" " * 2_000_001 + b"</testsuite>").outcome == "ambiguous"


# --- Container configuration ---------------------------------------------------


def argv_for(tmp_path: Path) -> list[str]:
    return build_docker_argv(
        docker="docker",
        name="sb-test",
        work_dir=tmp_path,
        command=build_pytest_command(),
        settings=get_settings(),
    )


def option(argv: list[str], name: str) -> list[str]:
    return [argv[i + 1] for i, value in enumerate(argv) if value == name]


def test_container_is_locked_down(tmp_path):
    argv = argv_for(tmp_path)
    settings = get_settings()

    assert option(argv, "--network") == ["none"]
    assert option(argv, "--cap-drop") == ["ALL"]
    assert option(argv, "--security-opt") == ["no-new-privileges"]
    assert "--read-only" in argv
    assert "--privileged" not in argv
    assert option(argv, "--user") == ["10001:10001"]
    assert (
        option(argv, "--memory")
        == option(argv, "--memory-swap")
        == [f"{settings.sandbox_memory_mb}m"]
    )
    assert option(argv, "--pids-limit") == [str(settings.sandbox_pids_limit)]
    assert option(argv, "--cpus") == [str(settings.sandbox_cpus)]
    tmpfs = option(argv, "--tmpfs")
    assert (
        len(tmpfs) == 1
        and "noexec" in tmpfs[0]
        and f"size={settings.sandbox_tmpfs_mb}m" in tmpfs[0]
    )
    assert "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1" in option(argv, "--env")


def test_only_the_scratch_copy_is_mounted_read_only(tmp_path):
    argv = argv_for(tmp_path)

    mounts = option(argv, "--mount")
    assert mounts == [f"type=bind,source={tmp_path},target=/work,readonly"]
    assert "-v" not in argv and "--volume" not in argv
    assert not any("docker.sock" in value for value in argv)
    assert "--env-file" not in argv
    # The host environment (API keys etc.) is never forwarded.
    assert all(not env.startswith(("GROQ", "AWS", "GITHUB")) for env in option(argv, "--env"))


def test_prepare_copy_leaves_out_secrets_and_applies_overrides(tmp_path):
    workspace, dest = tmp_path / "ws", tmp_path / "copy"
    (workspace / "pkg").mkdir(parents=True)
    (workspace / "pkg" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (workspace / ".env").write_text("GROQ_API_KEY=secret\n", encoding="utf-8")
    (workspace / ".env.test").write_text("TOKEN=secret\n", encoding="utf-8")
    (workspace / ".git").mkdir()
    (workspace / ".git" / "config").write_text("[core]\n", encoding="utf-8")
    dest.mkdir()

    prepare_copy(
        workspace, dest, {"pkg/a.py": "x = 2\n", "tests/test_new.py": "def test(): pass\n"}
    )

    copied = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
    assert copied == ["pkg/a.py", "tests/test_new.py"]
    assert (dest / "pkg" / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    assert (workspace / "pkg" / "a.py").read_text(encoding="utf-8") == "x = 1\n"


def test_prepare_copy_rejects_escaping_override(tmp_path):
    (tmp_path / "ws").mkdir()
    with pytest.raises(ValueError):
        prepare_copy(tmp_path / "ws", tmp_path, {"../evil.py": "x"})


def test_capped_reader_discards_flood():
    reader = _CappedReader(io.BytesIO(b"a" * 1_000_000), limit=1_000)
    reader.run()

    assert reader.data() == b"a" * 1_000
    assert reader.overflow is True


def test_not_run_without_docker(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.shutil, "which", lambda _name: None)

    def no_popen(*_args, **_kwargs):
        raise AssertionError("must not execute anything on the host")

    monkeypatch.setattr(runner.subprocess, "Popen", no_popen)

    run = run_tests(tmp_path, build_pytest_command())

    assert run.ran is False
    assert "Docker is not installed" in run.reason
    assert run.result is None


# --- Real containers (skipped without Docker and the sandbox image) -----------------

docker = pytest.mark.skipif(
    docker_unavailable_reason() is not None,
    reason="Docker and the sandbox image are not available.",
)


def sandbox_repo(tmp_path: Path, test_body: str) -> Path:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_sandbox_case.py").write_text(test_body, encoding="utf-8")
    return tmp_path


@docker
def test_real_pass_and_fail(tmp_path):
    repo = sandbox_repo(
        tmp_path, "def test_ok():\n    assert True\n\ndef test_bad():\n    assert 1 == 2\n"
    )

    run = run_tests(repo, build_pytest_command())

    assert run.result.outcome == "failed"
    assert (run.result.counts.passed, run.result.counts.failed) == (1, 1)


@docker
def test_real_network_is_blocked(tmp_path):
    repo = sandbox_repo(
        tmp_path,
        "import socket\n\ndef test_net():\n"
        "    socket.create_connection(('1.1.1.1', 53), timeout=3)\n",
    )

    assert run_tests(repo, build_pytest_command()).result.outcome == "failed"


@docker
def test_real_cannot_write_repository_or_read_host_secrets(tmp_path):
    repo = sandbox_repo(
        tmp_path,
        "import os, pytest\n\n"
        "def test_write_repo():\n    open('pwned.txt', 'w').write('x')\n\n"
        "def test_env():\n    assert 'GROQ_API_KEY' not in os.environ\n",
    )

    run = run_tests(repo, build_pytest_command())

    assert run.result.counts.failed == 1  # the write fails; the env check passes
    assert not (repo / "pwned.txt").exists()


@docker
def test_real_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "sandbox_timeout_seconds", 10)
    repo = sandbox_repo(tmp_path, "import time\n\ndef test_hang():\n    time.sleep(600)\n")

    assert run_tests(repo, build_pytest_command()).result.outcome == "timeout"


@docker
def test_real_output_flood_is_truncated(tmp_path):
    # The test fails so pytest prints its captured stdout in the report (a passing
    # test's output is never shown, which would not exercise the output cap).
    repo = sandbox_repo(
        tmp_path,
        "import sys\n\n"
        "def test_flood():\n    sys.stdout.write('x' * 50_000_000)\n    assert False\n",
    )

    run = run_tests(repo, build_pytest_command())

    assert run.ran
    assert run.output_truncated is True
    assert len(run.output) <= get_settings().sandbox_max_output_kb * 1024


@docker
def test_real_fork_bomb_is_stopped_by_pids_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "sandbox_timeout_seconds", 30)
    repo = sandbox_repo(
        tmp_path,
        "import os, time\n\n"
        "def test_fork():\n"
        "    forked = 0\n"
        "    for _ in range(100_000):\n"
        "        try:\n"
        "            pid = os.fork()\n"
        "        except OSError:\n"
        "            break\n"
        "        if pid == 0:\n"
        "            time.sleep(60)\n"
        "            os._exit(0)\n"
        "        forked += 1\n"
        "    assert forked < 100_000, 'fork never failed: pids limit not enforced'\n",
    )

    run = run_tests(repo, build_pytest_command())

    assert run.ran  # the host survived and the run finished or was killed cleanly
    assert run.result.outcome != "ambiguous" or run.result.exit_code is not None


def test_docker_marker_reason_is_clear():
    reason = docker_unavailable_reason()
    if shutil.which("docker") is None:
        assert reason == "Docker is not installed, so tests were not run."
