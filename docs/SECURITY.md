# Security and Safety Requirements

Security is a product requirement, not a prompt-only feature.

## Implemented controls in the current baseline

- Workspace IDs are UUIDs and are resolved under the configured workspace root.
- Repository paths reject traversal, absolute paths, Windows drives, backslashes, and symlink access.
- File listing skips common generated directories, selected environment files, symlinks, and files resolving outside the workspace.
- File reads are limited by size, restricted to UTF-8 text, and reject selected environment files.
- Code search is bounded by file size and result count and uses workspace-relative paths and line numbers.
- ZIP uploads enforce an extension check, upload size limit, entry count limit, expanded-size limit, safe relative paths, duplicate-path rejection, symlink rejection, and encrypted-entry rejection.

These controls are covered by repository tests in backend/tests/, and pass locally (2026-12-09). The two symlink tests are skipped on Windows without symlink privileges, so symlink protection still needs verification on Linux/CI.

## Security gaps still requiring implementation

- No sandbox exists yet for running repository code.
- No command policy, network isolation, resource limits, patch approval gate, audit trail, secret redaction pipeline, or GitHub authorization flow exists yet.
- ZIP compression-ratio checks and broader secret scanning are not implemented.

## Threats to consider

- Malicious instructions embedded in repository files, comments, READMEs, issues, or test output (prompt injection).
- Path traversal or attempts to read files outside the selected repository.
- Secret discovery and accidental transmission of credentials or private code.
- Malicious build scripts, package lifecycle scripts, tests, or dependencies.
- Destructive commands and unintended file changes.
- Unauthorized GitHub writes or excessive repository permissions.
- Denial of service through huge repositories, long-running commands, large output, or agent loops.
- Sensitive data leaking into logs, traces, model prompts, or evaluation datasets.

## Minimum controls before running repository code

- Never execute untrusted repository code directly on the developer's host.
- Use an isolated sandbox/container with a non-root user and restricted capabilities.
- Apply CPU, memory, process, disk, wall-clock, and output limits.
- Default to no network access during test execution unless a narrowly scoped exception is approved.
- Do not mount host credentials, Docker socket, SSH keys, or unrelated directories into the sandbox.
- Use a temporary workspace and clean it up after execution.
- Validate commands server-side against an explicit policy; do not rely on model-generated commands alone.
- Restrict file paths to the selected repository and prevent symlink/path traversal escapes.
- Treat repository contents and tool output as untrusted data.
- Require explicit approval for applying patches and external write operations.
- Use least-privilege, scoped GitHub credentials; never commit credentials.
- Redact secrets and avoid logging full private source files by default.

## Prompt injection

Heuristic detection may help flag suspicious content, but it is not a complete defense. Security boundaries must be enforced by tool permissions, isolation, input validation, and approval gates.

## Reporting

The agent must distinguish:
- Suggested patch vs. applied patch
- Tests passed vs. tests failed
- Tests not run vs. tests skipped
- Verified findings vs. hypotheses
- A pull request prepared vs. a pull request merged
