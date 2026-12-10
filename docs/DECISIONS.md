# Architecture and Product Decisions

Record significant decisions with status and rationale. Do not treat proposed options as finalized.

## Decision status

- **Proposed:** candidate option; not approved.
- **Accepted:** approved and should be followed.
- **Superseded:** replaced by a later decision.

## DEC-001 — Separate project from AI Developer Assistant
- **Status:** Accepted
- **Decision:** Build the Autonomous AI Software Engineer as a separate project/repository.
- **Rationale:** It should demonstrate a distinct product capability rather than duplicate the existing RAG-focused assistant.
- **Consequence:** Reuse ideas or well-isolated modules only when they genuinely fit; do not copy the whole previous codebase by default.

## DEC-002 — Human approval for consequential actions
- **Status:** Accepted
- **Decision:** The system must show proposed changes and require explicit approval before applying patches or performing external write actions.
- **Rationale:** AI-generated code can be incorrect, and repository actions can have side effects.
- **Consequence:** Approval state, diff review, and authorization checks are part of the design.

## DEC-003 — Prefer free/low-cost LLM access during learning
- **Status:** Accepted as a constraint; provider details remain provisional
- **Decision:** Prefer a free API tier such as Groq when the current model supports required tool calling.
- **Rationale:** Keep learning and experimentation affordable.
- **Consequence:** Handle quotas and provider changes gracefully; do not promise unlimited free usage.

## DEC-004 — Initial stack
- **Status:** Proposed
- **Candidates:** Python, FastAPI, Pydantic, LangGraph, Groq API, React, TypeScript.
- **Open:** Repository connection method, database, sandbox technology, and hosting.
- **Next step:** Validate requirements and record a decision before implementation.

## DEC-005 — Phase 1 repository input baseline
- **Status:** Implemented baseline; not a final product decision
- **Decision in current code:** Use ZIP upload to create a UUID workspace under a configured filesystem root, then expose read-only list, read, and literal-search operations.
- **Rationale:** This provides a small, locally testable repository-understanding slice without requiring GitHub credentials or consequential writes.
- **Consequence:** The implementation must remain read-only until patch approval and sandbox decisions are accepted. ZIP lifecycle cleanup, persistence, and authorized remote repository input remain open.

## DEC-006 — Phase 1 repository safety baseline
- **Status:** Implemented baseline; further hardening required
- **Decision in current code:** Reject traversal, absolute/drive paths, symlinks, selected secret files, unsafe ZIP entries, encrypted ZIP entries, duplicate archive paths, and configured size/result-limit violations.
- **Rationale:** Establish basic repository-boundary protections before adding model-driven tools or code execution.
- **Consequence:** These controls are not a substitute for the future isolated sandbox, command policy, secret redaction, or approval gate.

## DEC-007 — LLM provider and default model
- **Status:** Implemented default; awaiting developer confirmation
- **Decision in current code:** Groq through langchain-groq, default model `openai/gpt-oss-120b` (a production Groq model with tool calling, checked 2026-12-09). Model, temperature, timeout and retries are set only in `app/config.py`.
- **Rationale:** Free-tier access, tool-calling support, and an existing dependency.
- **Consequence:** Free-tier token-per-minute limits are low, so tool output is capped and older tool output is compacted. Rate-limit errors surface as clear run failures. The model can be changed with `LLM_MODEL`.

## DEC-008 — Run persistence with SQLite
- **Status:** Implemented default; awaiting developer confirmation
- **Decision in current code:** Python's built-in `sqlite3` stores runs and events in `data/app.db` (git-ignored). No ORM or new dependency.
- **Rationale:** Zero setup, adequate for a single-process learning/demo deployment.
- **Consequence:** Not suitable for multiple server processes. Revisit with PostgreSQL if deployment requires it. Events store summaries only, not file contents.

## DEC-009 — Data sent to the LLM provider
- **Status:** Implemented default; awaiting developer confirmation
- **Decision in current code:** File listings and redacted file/search content that the agent requests are sent to the configured provider. The UI warns that only sample or open-source repositories should be used.
- **Rationale:** Investigation is impossible without showing the model code. Redaction reduces, but does not eliminate, the risk of sending secrets.
- **Consequence:** Private repositories need an explicit privacy decision (provider terms, self-hosted model, or opt-in) before use.

## DEC-010 — Temporary minimal UI
- **Status:** Implemented as a stop-gap; React + TypeScript (DEC-004) remains the planned frontend
- **Decision in current code:** A single static HTML page with vanilla JavaScript served at `/ui`; it renders all model and repository text with `textContent`.
- **Rationale:** Meets the Phase 2 "minimal frontend" goal without adding Node tooling before the Phase 3 diff-review UI needs it.
- **Consequence:** Replace it with the React app when Phase 3 review screens are built.
