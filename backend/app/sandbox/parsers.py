"""Turn pytest output into a test result.

The rule: never report "passed" unless the evidence agrees. The JUnit XML and the
pytest exit code must tell the same story; otherwise the result is "ambiguous".

Note that both are produced by the repository's own code, which can lie (for
example a conftest.py that rewrites reports). The sandbox stops that code from
causing harm; it cannot make it honest. Results are labelled accordingly.
"""

import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from typing import Literal

Outcome = Literal["passed", "failed", "error", "no_tests", "timeout", "ambiguous"]

MAX_JUNIT_BYTES = 2_000_000
MAX_FAILURES = 20
MAX_MESSAGE_CHARS = 500

# pytest exit codes: https://docs.pytest.org/en/stable/reference/exit-codes.html
EXIT_OK, EXIT_TESTS_FAILED, EXIT_INTERRUPTED, EXIT_INTERNAL, EXIT_USAGE, EXIT_NO_TESTS = range(6)


@dataclass
class TestCounts:
    __test__ = False  # a result type, not a pytest test class

    total: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0


@dataclass
class TestResult:
    __test__ = False  # a result type, not a pytest test class

    outcome: Outcome
    exit_code: int | None
    counts: TestCounts = field(default_factory=TestCounts)
    failures: list[dict[str, str]] = field(default_factory=list)
    note: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def parse_junit(xml_bytes: bytes) -> tuple[TestCounts, list[dict[str, str]]]:
    """Parse pytest's JUnit XML. Raises ValueError if it is missing or malformed."""
    if not xml_bytes.strip():
        raise ValueError("empty JUnit report")
    if len(xml_bytes) > MAX_JUNIT_BYTES:
        raise ValueError("JUnit report too large")
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValueError(f"malformed JUnit report: {exc}") from exc

    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError(f"unexpected JUnit root element {root.tag!r}")

    counts = TestCounts()
    failures: list[dict[str, str]] = []
    for suite in suites:
        for case in suite.iter("testcase"):
            counts.total += 1
            name = f"{case.get('classname', '')}::{case.get('name', '')}".strip(":")
            problem = case.find("failure")
            kind = "failed"
            if problem is None:
                problem = case.find("error")
                kind = "error"
            if problem is not None:
                if kind == "failed":
                    counts.failed += 1
                else:
                    counts.errors += 1
                if len(failures) < MAX_FAILURES:
                    message = problem.get("message") or (problem.text or "")
                    failures.append(
                        {"test": name[:300], "kind": kind, "message": message[:MAX_MESSAGE_CHARS]}
                    )
            elif case.find("skipped") is not None:
                counts.skipped += 1
            else:
                counts.passed += 1
    return counts, failures


def interpret(exit_code: int | None, junit: bytes | None, *, timed_out: bool = False) -> TestResult:
    """Combine the exit code and the JUnit report into one cautious result."""
    if timed_out:
        return TestResult(
            "timeout", exit_code, note="The test run hit the time limit and was stopped."
        )

    counts, failures, parse_error = TestCounts(), [], None
    if junit is not None:
        try:
            counts, failures = parse_junit(junit)
        except ValueError as exc:
            parse_error = str(exc)

    if exit_code == EXIT_NO_TESTS:
        return TestResult("no_tests", exit_code, counts, note="pytest collected no tests.")
    if exit_code in (EXIT_INTERRUPTED, EXIT_INTERNAL, EXIT_USAGE):
        return TestResult(
            "error",
            exit_code,
            counts,
            failures,
            note=f"pytest could not complete (exit code {exit_code}).",
        )
    if junit is None or parse_error:
        return TestResult(
            "ambiguous",
            exit_code,
            note=f"No usable JUnit report ({parse_error or 'missing'}); the exit code alone is not trusted.",
        )

    broken = counts.failed + counts.errors
    if exit_code == EXIT_OK and broken == 0 and counts.passed > 0:
        return TestResult("passed", exit_code, counts)
    if exit_code == EXIT_TESTS_FAILED and broken > 0:
        return TestResult("failed", exit_code, counts, failures)
    return TestResult(
        "ambiguous",
        exit_code,
        counts,
        failures,
        note=f"Exit code {exit_code} does not match the report ({counts.passed} passed, {broken} failed or errored).",
    )
