"""Run a repository's tests inside a locked-down Docker container.

Repository code is untrusted, so it only ever runs in the container. There is no
fallback to the host: if Docker is unavailable the run is reported as not run.

Isolation (see build_docker_argv):
- a scratch copy of the workspace (secrets files and ignored dirs left out), mounted
  read-only; never the workspace itself, the Docker socket, or any other host path;
- no network, all Linux capabilities dropped, no privilege escalation, non-root user;
- read-only root filesystem; the only writable place is a size-limited tmpfs /tmp;
- CPU, memory (no swap), process-count, open-file and wall-clock limits;
- output read through pipes with byte caps, so nothing the tests print is stored
  beyond the cap (no host disk use from test output).
"""

import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

from app.config import Settings, get_settings
from app.core.redaction import redact_secrets
from app.sandbox.parsers import MAX_JUNIT_BYTES, TestResult, interpret
from app.sandbox.policy import TestCommand
from app.services.repository_service import list_repository_files, resolve_workspace_path

CONTAINER_WORKDIR = "/work"
SANDBOX_USER = "10001:10001"


@dataclass
class SandboxRun:
    ran: bool
    result: TestResult | None = None
    output: str = ""
    output_truncated: bool = False
    seconds: float = 0.0
    reason: str | None = None  # why it did not run
    redactions: int = 0
    command: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "ran": self.ran,
            "result": self.result.to_dict() if self.result else None,
            "output": self.output,
            "output_truncated": self.output_truncated,
            "seconds": self.seconds,
            "reason": self.reason,
            "redactions": self.redactions,
            "command": self.command,
        }


def docker_unavailable_reason(settings: Settings | None = None) -> str | None:
    """None if the docker CLI can reach a daemon and the sandbox image exists."""
    settings = settings or get_settings()
    docker = shutil.which("docker")
    if docker is None:
        return "Docker is not installed, so tests were not run."
    try:
        probe = subprocess.run(
            [docker, "image", "inspect", "--format", "{{.Id}}", settings.sandbox_image],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "Docker did not respond, so tests were not run."
    if probe.returncode != 0:
        error = probe.stderr.lower()
        if "daemon" in error or "connect" in error:
            return "The Docker daemon is not running, so tests were not run."
        return (
            f"Sandbox image {settings.sandbox_image!r} is not built "
            "(see docker/sandbox.Dockerfile), so tests were not run."
        )
    return None


def build_docker_argv(
    *, docker: str, name: str, work_dir: Path, command: TestCommand, settings: Settings
) -> list[str]:
    memory = f"{settings.sandbox_memory_mb}m"
    return [
        docker,
        "run",
        "--rm",
        "--interactive=false",
        "--name",
        name,
        "--network",
        "none",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--read-only",
        "--tmpfs",
        f"/tmp:rw,noexec,nosuid,nodev,size={settings.sandbox_tmpfs_mb}m",
        "--user",
        SANDBOX_USER,
        "--memory",
        memory,
        "--memory-swap",
        memory,
        "--cpus",
        str(settings.sandbox_cpus),
        "--pids-limit",
        str(settings.sandbox_pids_limit),
        "--ulimit",
        "nofile=256:256",
        "--mount",
        f"type=bind,source={work_dir},target={CONTAINER_WORKDIR},readonly",
        "--workdir",
        CONTAINER_WORKDIR,
        "--env",
        "PYTHONDONTWRITEBYTECODE=1",
        "--env",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1",
        "--env",
        "HOME=/tmp",
        settings.sandbox_image,
        *command.argv,
    ]


def prepare_copy(workspace: Path, dest: Path, overrides: dict[str, str] | None = None) -> None:
    """Copy the workspace's regular files into dest, then apply file overrides.

    Uses the same listing as the read-only tools: no symlinks, no ignored
    directories, no .env files. Overrides are validated patch results.
    """
    for relative in list_repository_files(workspace):
        if Path(relative).name.startswith(".env"):
            continue
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(resolve_workspace_path(workspace, relative), target)
    for relative, content in (overrides or {}).items():
        if Path(relative).name.startswith(".env"):
            continue
        resolve_workspace_path(workspace, relative)  # same path rules as the patch
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))


class _CappedReader(threading.Thread):
    """Drain a pipe, keeping at most `limit` bytes so a flood of output costs nothing."""

    def __init__(self, stream: IO[bytes], limit: int) -> None:
        super().__init__(daemon=True)
        self.stream, self.limit = stream, limit
        self.chunks: list[bytes] = []
        self.kept = 0
        self.overflow = False

    def run(self) -> None:
        while chunk := self.stream.read(65_536):
            room = self.limit - self.kept
            if room > 0:
                self.chunks.append(chunk[:room])
                self.kept += min(len(chunk), room)
            if len(chunk) > room:
                self.overflow = True

    def data(self) -> bytes:
        return b"".join(self.chunks)


def run_tests(
    workspace: Path,
    command: TestCommand,
    *,
    overrides: dict[str, str] | None = None,
    settings: Settings | None = None,
) -> SandboxRun:
    """Run `command` against a scratch copy of `workspace` (plus overrides) in Docker."""
    settings = settings or get_settings()
    reason = docker_unavailable_reason(settings)
    if reason:
        return SandboxRun(ran=False, reason=reason, command=list(command.argv))
    docker = shutil.which("docker") or "docker"

    with tempfile.TemporaryDirectory(prefix="sandbox-") as tmp:
        work_dir = Path(tmp) / "work"
        work_dir.mkdir()
        prepare_copy(workspace, work_dir, overrides)
        # The container user is not the host user: make the read-only copy readable.
        for path in [work_dir, *work_dir.rglob("*")]:
            path.chmod(0o755 if path.is_dir() else 0o644)

        name = f"ai-swe-sandbox-{uuid.uuid4().hex[:12]}"
        argv = build_docker_argv(
            docker=docker, name=name, work_dir=work_dir, command=command, settings=settings
        )
        started = time.monotonic()
        timed_out = False
        process = subprocess.Popen(
            argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        assert process.stdout is not None and process.stderr is not None
        junit_reader = _CappedReader(process.stdout, MAX_JUNIT_BYTES)
        output_reader = _CappedReader(process.stderr, settings.sandbox_max_output_kb * 1024)
        junit_reader.start()
        output_reader.start()
        try:
            exit_code: int | None = process.wait(timeout=settings.sandbox_timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            # Killing the CLI client does not stop the container; kill it by name.
            subprocess.run([docker, "kill", name], capture_output=True, timeout=30, check=False)
            process.kill()
            process.wait(timeout=30)
            exit_code = None
        junit_reader.join(timeout=10)
        output_reader.join(timeout=10)
        seconds = round(time.monotonic() - started, 2)

    output, redactions = redact_secrets(output_reader.data().decode("utf-8", errors="replace"))
    junit = None if junit_reader.overflow else junit_reader.data() or None
    return SandboxRun(
        ran=True,
        result=interpret(exit_code, junit, timed_out=timed_out),
        output=output,
        output_truncated=output_reader.overflow,
        seconds=seconds,
        redactions=redactions,
        command=list(command.argv),
    )
