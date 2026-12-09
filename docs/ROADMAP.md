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

Phase 1 status: In progress. The current read-only slice is implemented, but dependency reconciliation, broader file-policy decisions, cleanup/lifecycle behavior, and evaluation repositories remain.

## Phase 2 — Investigation agent
- [ ] Add bounded LangGraph workflow
- [ ] Define typed task state and tool schemas
- [ ] Integrate a compatible LLM through centralized configuration
- [ ] Add repository investigation and test-discovery tools
- [ ] Add timeouts, iteration caps, cancellation, and structured errors
- [ ] Evaluate on a small curated task set

## Phase 3 — Patch proposal and review
- [ ] Generate patch/diff proposals
- [ ] Validate patch paths and reject out-of-scope changes
- [ ] Build a review UI
- [ ] Require explicit approval before applying changes
- [ ] Add patch validation tests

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
