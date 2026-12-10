"""Which test commands may run in the sandbox.

Commands are never taken as free text. Callers give test targets (paths or pytest
node ids inside the repository) and a few known flags; this module builds the argv.
Anything else is rejected before a container is started.
"""

import re
from dataclasses import dataclass

# Fixed entry script baked into the sandbox image (docker/sandbox_entry.py). It runs
# pytest with the arguments below, sends test output to stderr, and prints only the
# JUnit report to stdout, so the two channels cannot be mixed by the tests.
ENTRYPOINT = "/opt/sandbox/entry.py"
# Inside the size-limited tmpfs.
JUNIT_PATH = "/tmp/junit.xml"

ALLOWED_FLAGS = frozenset({"-q", "-v", "-x", "-rA", "--tb=short", "--tb=line", "--tb=no"})
MAX_TARGETS = 50
MAX_TARGET_LENGTH = 300

# A repository-relative path, optionally followed by "::test_name" parts.
_TARGET = re.compile(r"^[A-Za-z0-9_./\-]+(::[A-Za-z0-9_\[\]\-.]+)*$")


class PolicyError(ValueError):
    """The requested test command is not allowed."""


@dataclass(frozen=True)
class TestCommand:
    __test__ = False  # not a pytest test class

    argv: tuple[str, ...]


def _check_target(target: str) -> None:
    path = target.split("::", 1)[0]
    if (
        not target
        or len(target) > MAX_TARGET_LENGTH
        or not _TARGET.fullmatch(target)
        or target.startswith(("-", "/"))
        or ".." in path.split("/")
    ):
        raise PolicyError(f"Test target not allowed: {target[:80]!r}")


def build_pytest_command(
    targets: list[str] | None = None, flags: list[str] | None = None
) -> TestCommand:
    """Build the sandbox command (the entry script plus pytest arguments), or raise PolicyError."""
    targets = list(targets or [])
    flags = list(flags or ["-q", "-rA"])
    if len(targets) > MAX_TARGETS:
        raise PolicyError(f"Too many test targets (max {MAX_TARGETS}).")
    for flag in flags:
        if flag not in ALLOWED_FLAGS:
            raise PolicyError(f"Flag not allowed: {flag[:40]!r}")
    for target in targets:
        _check_target(target)

    argv = (
        "python",
        ENTRYPOINT,
        *flags,
        # No cache writes (the repository is mounted read-only).
        "-p",
        "no:cacheprovider",
        f"--junitxml={JUNIT_PATH}",
        "--",
        *targets,
    )
    return TestCommand(argv=argv)
