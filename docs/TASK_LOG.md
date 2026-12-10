# Task Log

Use this file as a compact handoff log between sessions. Record outcomes, not every conversational detail.

## Current status

- **Phase:** Phases 1–3 implemented; real-model baseline pending
- **Status:** Implemented and tested with a scripted fake LLM
- **Last update:** Phase 3 patch proposal, approval/apply, React review UI
- **Next action:** Add GROQ_API_KEY, run `eval/run_eval.py` in both modes to record baseline metrics, confirm DEC-007 to DEC-013, then plan Phase 4 (sandbox).

## Session entries

### Initial planning
- Defined the working concept: Autonomous AI Software Engineer.
- Decided this should be a separate project from the existing AI Developer Assistant.
- Identified the main differentiator: repository investigation, patch proposals, controlled test execution, verification, and optional pull-request preparation.
- Established that free/low-cost LLM API access is preferred where feasible.
- The initial backend implementation is now present; earlier documentation was stale and has been corrected below.

### 2026-10-21 — Codebase audit and documentation synchronization
- **Goal:** Compare the actual repository with the planning documents and update documentation without changing application code.
- **Changes:** Documented the implemented FastAPI health/root routes, workspace creation, ZIP upload/extraction, read-only repository listing/reading/search, security controls, tests, and remaining roadmap gaps.
- **Checks run:** Static file and source inspection only. Repository tests were not executed.
- **Result:** Phase 1 read-only repository understanding is partially implemented; the full agent product remains unimplemented.
- **Open issues:** fastapi_swagger_ui_theme is imported but not visible in dependency manifests; max_upload_size_mb is duplicated in backend/app/config.py; no sandbox, persistence, frontend, patch approval, or LLM workflow exists.
- **Next action:** Reconcile dependencies/configuration, decide the remaining Phase 0 architecture questions, and add lifecycle/evaluation coverage.

### 2026-12-09 — Dependency, configuration, and lint clean-up
- **Goal:** Resolve the follow-ups from the documentation audit without changing behavior.
- **Changes:** Declared fastapi-swagger-ui-theme and python-multipart in the manifests; removed the duplicate max_upload_size_mb setting; applied Ruff fixes (import order, unused import/variable, Annotated upload parameter); configured Ruff to treat app as first-party; git-ignored local data/.
- **Checks run:** pytest (29 passed, 2 skipped: symlink tests need symlink privileges on Windows); ruff check (pass); app import, /health, and /docs smoke check; pip dry-run install of requirements.txt.
- **Result:** The backend installs from declared dependencies and lint is clean. Behavior is unchanged.
- **Open issues:** Symlink tests are unverified on this machine; ruff format has not been applied (13 files would be reformatted).
- **Next action:** Workspace lifecycle, line-bounded reads with redaction, compression-ratio check, and evaluation repositories.

### 2026-12-09 — Workspace lifecycle, line-range reads, redaction, ZIP ratio
- **Goal:** Finish the remaining Phase 1 code items.
- **Changes:** Added `core/redaction.py` (pattern-based secret redaction, line-count preserving) applied to file reads and search; `read_repository_file_lines` and `start_line`/`end_line` on the read API and `read_file` tool; `GET` and `DELETE /api/v1/workspaces/{id}`; TTL cleanup of expired workspaces on startup and on workspace creation; per-entry ZIP compression-ratio limit. New settings: `max_compression_ratio` (100), `workspace_ttl_hours` (24; 0 disables cleanup).
- **Checks run:** pytest (67 passed, 3 skipped: symlink tests need symlink privileges on Windows); ruff check (pass); route and /docs smoke check.
- **Result:** Phase 1 code items are implemented; behavior of existing endpoints is unchanged except the file-read response has extra fields and returned text is redacted.
- **Open issues:** Symlink-related tests unverified on Windows; no periodic cleanup timer; redaction is heuristic; evaluation repositories not yet built.
- **Next action:** Seeded-bug evaluation repositories.

### 2026-12-09 — Evaluation dataset and Phase 2 investigation agent
- **Goal:** Complete Phase 1 (evaluation repos) and Phase 2 (bounded read-only investigation agent) with tests.
- **Changes:** `eval/` with 10 seeded-bug repos, `tasks.json`, verifier and harness CLIs; `app/agent/` (LLM wrapper + scripted fake, prompts, report schema with evidence checks, LangGraph graph with limits/cancellation/compaction); `app/tools/registry.py`; `app/db/database.py` (SQLite); `app/services/run_service.py`; run API with events and SSE; `/ui` page; startup recovery of interrupted runs; 409 when deleting a workspace with an active run; leading `/` paths rejected explicitly.
- **Checks run:** pytest 138 passed, 3 skipped (symlink tests on Windows); threaded run tests repeated 3x; ruff check passes; all 10 seeded bugs verified fail-before/pass-after; UI exercised in a browser against a local server using the scripted model.
- **Result:** Phases 1 and 2 implemented. Agent quality with a real model is unmeasured.
- **Open issues:** No GROQ_API_KEY configured, so no real-model baseline yet; DEC-007 to DEC-010 need confirmation; symlink tests unverified on Windows; no API authentication.
- **Next action:** Real-model evaluation baseline, then Phase 3 planning.

### 2026-12-10 — Phase 3: patch proposal and review
- **Goal:** Let the agent propose fixes that a human reviews, approves and applies, without the agent ever writing files.
- **Changes:** `app/patching/patches.py` (structured edits, in-memory validation, unified diff, hash + fingerprint, atomic apply with rollback); fix mode in the LangGraph graph (propose → validate → repair loop); `patches` and `patch_audit` tables with a `runs.mode` migration; `patch_service.py` (revalidate/stale, hash-bound approval, apply, audit); patch API routes; harness `--mode fix` with test-restoring patch scoring; React + TypeScript + Vite UI in `frontend/` served at `/ui` (old static page removed); DEC-011 to DEC-013.
- **Checks run:** pytest 188 passed, 4 skipped (symlink tests on Windows); ruff check passes; `tsc -b`, Vitest (12 passed) and `vite build` pass; full UI flow checked in a browser against a local server with the scripted model (rejected first patch, validated second, approve, apply, audit).
- **Result:** Phase 3 implemented. Patch quality with a real model is unmeasured.
- **Open issues:** No GROQ_API_KEY, so no real-model baseline; no authentication (actor is `local-user`); applied patches are not tested until Phase 4; symlink tests unverified on Windows.
- **Next action:** Real-model baseline in both modes, then Phase 4 sandbox design.

## Entry template

### YYYY-MM-DD — Short title
- **Goal:**
- **Changes:**
- **Checks run:**
- **Result:**
- **Open issues:**
- **Next action:**
