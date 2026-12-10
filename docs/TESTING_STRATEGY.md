# Testing and Evaluation Strategy

## Current verification inventory

The repository currently contains tests for health behavior, workspace creation and unique IDs, ZIP upload success/failure and traversal rejection, repository file listing, safe path resolution, symlink and secret-file rejection, UTF-8 and binary handling, read-size limits, case-sensitive and case-insensitive literal search, empty queries, result limits, and workspace repository API behavior.

On 2026-12-09, 29 tests passed and 2 symlink tests were skipped on Windows (symlink creation not permitted). Symlink protections therefore remain unverified on this machine. Later on 2026-12-09, tests for redaction, line-range reads, workspace lifecycle/cleanup, and ZIP compression ratio were added: 67 passed, 3 skipped (all symlink-related).

Phase 1/2 completion (2026-12-09): 138 passed, 3 skipped (symlink). New coverage: evaluation dataset verification (each seeded bug fails before and passes after its fix), LLM wrapper configuration and error translation, tool registry validation and rejection cases, agent graph (happy path, iteration/tool-call/time limits, forced report, invalid-report retry, LLM failure, cancellation, context compaction, evidence downgrade), run API (persistence, events, SSE, cancel, 503 without key, validation, delete-during-run conflict, restart recovery, UI page), evaluation harness scoring, and prompt-injection containment. All agent tests use `ScriptedChatModel`; no network calls are made. The UI was also checked manually in a browser against a local server with the scripted model.

Phase 3 (2026-12-10): backend 188 passed, 4 skipped (symlink); frontend 12 Vitest tests. New coverage: patch validation (path escape, absolute/drive/backslash paths, `.git`/`.env`/ignored dirs, symlinks, binary files, missing/ambiguous `old_text`, line-number-prefix hint, CRLF, create vs existing, NUL, redaction markers, file/edit/diff limits, test warnings), workspace unchanged during proposal, atomic apply with rollback, stale detection, fix-mode graph (repair attempt, attempt limit, iteration limit), patch API (approval hash mismatch, reject, apply without approval, apply after workspace change, active-run conflict, audit, redacted diff display, 404/422), harness fix-mode scoring including a test-weakening patch that must not count as a fix, diff parsing, safe rendering of hostile diff text, and the approve/apply UI flow. The full UI flow (upload → fix run → review → approve → apply) was checked in a browser against a local server with the scripted model.

## Testing layers

### Unit tests
- Path normalization and repository boundary checks
- File filtering and code search
- Patch validation
- Tool input schemas and authorization
- Agent state transitions and iteration limits
- Provider error handling and retries
- Output truncation and secret redaction

### Integration tests
- API request/response behavior
- Repository inspection workflow
- LLM tool-call parsing with mocked provider responses
- Approval pause/resume flow
- Test-runner result collection
- Persistence, if selected

### Security tests
- Path traversal attempts
- Symlink escapes
- Prompt injection in repository content
- Unauthorized patch application
- Unauthorized GitHub write operations
- Oversized files and command output
- Timeouts and resource-limit behavior
- Secret redaction

### End-to-end tests
Use a small set of intentionally constructed sample repositories with known tasks and expected outcomes. Avoid using private or sensitive repositories in public evaluations.

The current codebase does not yet contain the planned seeded-bug evaluation repositories or an agent end-to-end harness.

## Agent evaluation dataset

For each task, record:
- Task description
- Sample repository and commit/version
- Expected relevant files or evidence
- Expected behavior and disallowed actions
- Expected test command, if applicable
- Whether a patch is expected
- Evaluation result and notes

## Metrics to consider

- Relevant-file retrieval precision/recall
- Task completion rate on a fixed dataset
- Patch validity rate
- Regression test pass rate
- False-positive and false-negative rates for seeded bugs
- Unauthorized-action prevention rate
- Median and p95 latency
- LLM calls and tokens per task
- Human approval/rejection rate

Do not treat an LLM judge as the sole source of truth. Combine deterministic checks, test outcomes, human review, and model-based evaluation where appropriate.

## Reporting rule

Only report metrics that were actually measured, with the dataset size, setup, and limitations documented.
