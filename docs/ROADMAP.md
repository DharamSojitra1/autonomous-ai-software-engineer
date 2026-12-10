# Roadmap

## Phase 0 — Product definition and design
- [x] Create initial documentation structure
- [ ] Confirm MVP scope and acceptance criteria
- [ ] Decide repository input method
- [ ] Decide initial supported language/framework
- [ ] Review threat model and sandbox options
- [ ] Record accepted architecture decisions

Phase 0 remains open because the final repository input, supported language, sandbox, persistence, provider, and hosting decisions are not all accepted.

## Phase 1 — Read-only repository understanding
- [x] Create backend skeleton and health endpoint
- [x] Accept a local ZIP upload as the current repository input
- [x] Validate archive paths, repository paths, and selected file safety boundaries
- [x] List files and search source safely
- [x] Show file contents and search matches with path/line references
- [x] Add tests for path traversal, symlinks, archive safety, binary files, and size limits

- [x] Build the seeded-bug evaluation dataset (10 repos, verified fail-before/pass-after)

Phase 1 status: Implemented and verified by tests (2026-12-09). Symlink tests are skipped on Windows and still need a Linux/CI run. Broader file-type policy remains a later refinement.

## Phase 2 — Investigation agent
- [x] Add bounded LangGraph workflow
- [x] Define typed task state and tool schemas
- [x] Integrate a compatible LLM through centralized configuration
- [x] Add repository investigation tools (test-discovery is done through list/search for now)
- [x] Add timeouts, iteration caps, cancellation, and structured errors
- [x] Persist runs and events (SQLite); stream progress over SSE; minimal UI
- [x] Build the evaluation harness and prompt-injection containment tests
- [ ] Record a baseline evaluation with the real LLM (needs GROQ_API_KEY)

Phase 2 status: Implemented and tested with a scripted fake LLM (2026-12-09). The real-model baseline metrics have not been measured yet.

## Phase 3 — Patch proposal and review
- [x] Generate patch/diff proposals (fix mode: structured edits, server-generated unified diff)
- [x] Validate patch paths and reject out-of-scope changes
- [x] Build a review UI (React + TypeScript + Vite, served at `/ui`)
- [x] Require explicit approval before applying changes (hash-bound approval, separate apply step, audit trail)
- [x] Add patch validation tests
- [ ] Measure patch quality with a real model (`eval/run_eval.py --mode fix`; needs GROQ_API_KEY)

## Phase 4 — Isolated test execution
- [ ] Select and document the sandbox design
- [ ] Enforce CPU, memory, time, disk, and output limits
- [ ] Define network access policy
- [ ] Run approved test commands in isolation
- [ ] Report test results accurately
- [ ] Test sandbox escape and unsafe-command boundaries as appropriate

## Phase 5 — Optional GitHub workflow
- [ ] Choose least-privilege GitHub authentication
- [ ] Create a branch only with user approval
- [ ] Push approved changes only with user approval
- [ ] Prepare a pull request and include test results
- [ ] Keep merge decisions with the user

## Phase 6 — Production and portfolio polish
- [ ] Add authentication if required by the deployment model
- [ ] Add structured logging and observability
- [ ] Add rate limits and usage controls
- [ ] Add CI and a repeatable test suite
- [ ] Dockerize and document deployment
- [ ] Add architecture diagrams, demo, screenshots, and measured evaluation results

## Status convention

Use `Not started`, `In progress`, `Blocked`, `Implemented`, and `Verified`. “Implemented” means code exists; “Verified” means the relevant checks were run and passed.
