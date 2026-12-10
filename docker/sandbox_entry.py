"""Sandbox entry point, baked into the image at /opt/sandbox/entry.py (read-only, root-owned).

Runs pytest with the given arguments. pytest's stdout and stderr both go to the
container's stderr; the container's stdout carries only the JUnit report, so test
code cannot inject text into the report channel by printing.

Exit code: pytest's exit code.
"""

import subprocess
import sys

JUNIT = "/tmp/junit.xml"
MAX_JUNIT_BYTES = 2_000_000

code = subprocess.call(
    [sys.executable, "-m", "pytest", *sys.argv[1:]],
    stdin=subprocess.DEVNULL,
    stdout=sys.stderr,
    stderr=sys.stderr,
)

try:
    with open(JUNIT, "rb") as handle:
        report = handle.read(MAX_JUNIT_BYTES + 1)
except OSError:
    report = b""

if len(report) <= MAX_JUNIT_BYTES:
    sys.stdout.buffer.write(report)
    sys.stdout.flush()
sys.exit(code)
