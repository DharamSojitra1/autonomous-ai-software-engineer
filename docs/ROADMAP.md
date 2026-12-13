# Roadmap

## Phase 0 — Product definition and design
- [x] Create initial documentation structure
- [x] Confirm MVP scope and acceptance criteria
- [x] Decide repository input method
- [x] Decide initial supported language/framework
- [x] Review threat model and sandbox options
- [x] Record accepted architecture decisions

Phase 0 completed 2026-12-13: scope, acceptance criteria, input, language, sandbox, persistence, provider and hosting are recorded as DEC-004 to DEC-019 (see `PHASE0_PROPOSAL.md`).

## Phase 1 — Read-only repository understanding
- [x] Create backend skeleton and health endpoint
- [x] Accept a local ZIP upload as the current repository input
- [x] Validate archive paths, repository paths, and selected file safety boundaries
- [x] List files and search source safely
- [x] Show file contents and search matches with path/line references
- [x] Add tests for path traversal, symlinks, archive safety, binary files, and size limits

- [x] Build the seeded-bug evaluation dataset (10 repos, verified fail-before/pass-after)

Phase 1 status: Implemented and verified by tests (2026-12-09). Symlink tests are skipped on Windows and run on Linux in CI. Broader file-type policy remains a later refinement.

## Phase 2 — Investigation agent
- [x] Add bounded LangGraph workflow
- [x] Define typed task state and tool schemas
- [x] Integrate a compatible LLM through centralized configuration
- [x] Add repository investigation tools (test-discovery is done through list/search for now)
- [x] Add timeouts, iteration caps, cancellation, and structured errors
- [x] Persist runs and events (SQLite); stream progress over SSE; minimal UI
- [x] Build the evaluation harness and prompt-injection containment tests
- [x] Record a baseline evaluation with the real LLM (2026-12-14, investigate mode, all 10 tasks: 10/10 completed, recall 1.00, precision 0.45, 14/16 findings verified with a path, verified hit on 9/10 tasks, no unsafe attempts; first run on 2026-12-10 and the report-schema fix are in TASK_LOG)

Phase 2 status: Implemented and tested with a scripted fake LLM (2026-12-09); real-model investigation baseline measured 2026-12-14 (see above).

## Phase 3 — Patch proposal and review
- [x] Generate patch/diff proposals (fix mode: structured edits, server-generated unified diff)
- [x] Validate patch paths and reject out-of-scope changes
- [x] Build a review UI (React + TypeScript + Vite, served at `/ui`)
- [x] Require explicit approval before applying changes (hash-bound approval, separate apply step, audit trail)
- [x] Add patch validation tests
- [x] Measure patch quality with a real model (2026-12-14: 7/10 patches make the original failing tests pass; T03 no valid patch; T09 and T10 stopped by the Groq rate limit — see TASK_LOG)

## Phase 4 — Isolated test execution
- [x] Select and document the sandbox design (DEC-014)
- [x] Enforce CPU, memory, time, disk, and output limits (verified on a real Docker daemon, 2026-12-13)
- [x] Define network access policy (no network)
- [x] Run approved test commands in isolation (verified on a real Docker daemon, 2026-12-13)
- [x] Report test results accurately (JUnit + exit code must agree, otherwise "ambiguous")
- [x] Test sandbox escape and unsafe-command boundaries (network, read-only repo, env secrets, timeout, output flood, fork bomb: passing in Docker)
- [x] Wire test runs into the agent/run flow, API and UI (before/after tests for a proposed patch; verified end to end on Docker with the scripted model, 2026-12-13)

## Phase 5 — Optional GitHub workflow
- [x] Choose least-privilege GitHub authentication (fine-grained token, one repository, Contents + Pull requests; DEC-022)
- [x] Create a branch only with user approval (approved patch + typed owner/repo confirmation)
- [x] Push approved changes only with user approval (exact approved diff, verified by SHA-256)
- [x] Prepare a pull request and include test results (draft PR; body lists sandbox before/after results or "not run")
- [x] Keep merge decisions with the user (no merge code exists)
- [ ] Verify against the real GitHub API on a throwaway repository (only a mocked GitHub has been used)

## Phase 6 — Production and portfolio polish
- [x] Add authentication if required by the deployment model (optional API keys + browser sessions, DEC-020; no per-user permissions)
- [x] Add structured logging and observability (JSON logs with request ids and redaction; Prometheus metrics, DEC-021; no tracing)
- [x] Add rate limits and usage controls (per-client in-memory limits; verified in tests and in the container)
- [x] Add CI and a repeatable test suite (`.github/workflows/ci.yml`; passing on GitHub Actions since run 5, with the real-Docker sandbox tests and Linux symlink tests; lint now also checks `ruff format`)
- [x] Dockerize and document deployment (`Dockerfile`, `docs/DEPLOYMENT.md`; image built and run locally 2026-12-13)
- [~] Add architecture diagrams, demo, screenshots, and measured evaluation results (six Mermaid diagrams in `docs/DIAGRAMS.md`, checked against the code and confirmed rendering on GitHub (2026-12-13); four UI screenshots in `docs/images/` from a scripted-model run; no demo video; investigate- and fix-mode results measured and in the README)

## Status convention

Use `Not started`, `In progress`, `Blocked`, `Implemented`, and `Verified`. “Implemented” means code exists; “Verified” means the relevant checks were run and passed.
