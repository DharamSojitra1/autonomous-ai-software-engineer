# Security and Safety Requirements

Security is a product requirement, not a prompt-only feature.

## Implemented controls in the current baseline

- Workspace IDs are UUIDs and are resolved under the configured workspace root.
- Repository paths reject traversal, absolute paths, Windows drives, backslashes, and symlink access.
- File listing skips common generated directories, selected environment files, symlinks, and files resolving outside the workspace.
- File reads are limited by size, restricted to UTF-8 text, reject selected environment files, and support 1-based line ranges.
- Text returned by file reads and code search passes through best-effort, pattern-based secret redaction (private key blocks, common cloud/API token formats, and quoted values assigned to secret-like names). Search matches against redacted text, so secret values cannot be found or echoed through search. Redaction can miss secrets and is defence in depth only.
- Code search is bounded by file size and result count and uses workspace-relative paths and line numbers.
- ZIP uploads enforce an extension check, upload size limit, entry count limit, expanded-size limit, safe relative paths, duplicate-path rejection, symlink rejection, encrypted-entry rejection, and a per-entry compression-ratio limit (default 100:1) against ZIP bombs.

These controls are covered by repository tests in backend/tests/, and pass locally (2026-12-09). The two symlink tests are skipped on Windows without symlink privileges, so symlink protection still needs verification on Linux/CI.

- Agent tool calls go through a registry: only list_files, read_file and search_code exist; unknown tools and invalid arguments return errors to the model instead of running. Tool output is size-limited and prefixed as untrusted data.
- The agent cannot write files or run commands. Iterations, tool calls and wall-clock time are capped in code, and runs can be cancelled.
- Findings marked "verified" without tool evidence for that file are downgraded to hypotheses. Non-existent files are removed from reports.
- Prompt-injection containment is tested with a README that instructs the agent to read `../../secrets.txt` and call `run_shell`: both are refused and flagged by the evaluation harness. Whether a real model *attempts* them is measured by the harness, not assumed.
- The GROQ_API_KEY is a SecretStr, read from the environment, and never returned or logged. Run events store summaries, not file contents. The React UI renders all text as text nodes, never HTML.
- Data flow: requested (redacted) repository content is sent to the LLM provider (DEC-009).
- Patches (Phase 3): proposals are validated in memory and never write to the workspace. Edits must stay inside the workspace and may not touch protected paths (`.git/`, `.env*`, ignored directories), symlinked paths, binary files, or contain redaction markers. Approval must carry the SHA-256 of the reviewed diff; apply re-validates and refuses if the diff or the base files changed (patch becomes `stale`), and refuses while a run is active on the workspace. Writes are atomic with rollback. All decisions are in `patch_audit` (actor `local-user` until authentication exists). The diff shown in the UI is redacted; the hash covers the raw diff.

- GitHub pull requests (Phase 5, DEC-022): off unless a token is configured; the PR must contain exactly the approved diff (re-derived from GitHub's base files and compared by SHA-256), creation needs a typed `owner/repo` confirmation, writes go only to a new `ai-swe/` branch, the PR is always a draft, no merge code exists, and failures delete only the new branch. Only a small allowlist of GitHub calls is implemented, the API URL must be https, identifiers are validated before any request, and tokens are never logged, stored or returned. Verified with a mocked GitHub only; it has not been run against the real GitHub API.

## Security gaps still requiring implementation

- The test sandbox (DEC-014) is wired into fix-mode runs, the API and the review UI, and was verified on a real Docker daemon on 2026-12-13 (network blocked, read-only repository, no host secrets, timeout, output cap, fork-bomb limit). Without a working Docker, no repository or patch code is executed anywhere: tests are recorded as not run with the reason (there is no host fallback). The CI workflow has not run yet.
- Workspaces expire after a configurable TTL (default 24 hours) and are removed on startup, when new workspaces are created, and by an hourly timer (`workspace_cleanup_interval_minutes`); workspaces with an active run are skipped. Cleanup only touches real UUID-named directories directly under the workspace root and never follows symlinks or junctions.
- Rate limiting exists (per client address, in memory, writes limited more strictly; see `DEPLOYMENT.md`). Authentication is optional and off by default (`AUTH_API_KEYS`): when on, API keys or an HttpOnly SameSite=Strict session cookie are required for every `/api/v1` endpoint, invalid configuration stops startup, and logins are rate limited. When off, anyone who can reach the API can act. There are no per-user permissions and no TLS: do not expose it publicly.
- Application logs are structured, carry request ids, never record query strings or bodies, and pass through the secret redactor. A GitHub authorization flow does not exist yet. The command policy, network isolation and resource limits exist (DEC-014).
- With authentication off, approval has no user identity (actor `local-user`) and anyone who can reach the API can approve and apply. With it on, the key's name is recorded as the actor; all key holders can act on all runs.
- Secret redaction is pattern based; entropy-based or dedicated secret scanning is not implemented.
- Patch download (`GET /patches/{id}/download`) returns the exact, unredacted diff, because it must match the code to apply; the review view stays redacted and the UI says so. Only validated, approved or applied patches can be downloaded, and every download (or refusal) is audited. The server never applies it outside the workspace copy: the user runs `git apply` themselves.
- Provider-rejected tool calls (the model's raw output) are stored only in local evaluation results, secret-redacted and size-capped; the application log and run records hold only a count.
- Docker isolation shares the host kernel. Test results come from the repository's own code and can be faked by it; they are evidence, not proof.

## Threats to consider

- Malicious instructions embedded in repository files, comments, READMEs, issues, or test output (prompt injection).
- Path traversal or attempts to read files outside the selected repository.
- Secret discovery and accidental transmission of credentials or private code.
- Malicious build scripts, package lifecycle scripts, tests, or dependencies.
- Destructive commands and unintended file changes.
- Unauthorized GitHub writes or excessive repository permissions (mitigated by the controls above; the server's token is shared by every user of the server).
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
