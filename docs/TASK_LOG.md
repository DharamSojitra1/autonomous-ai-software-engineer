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

### 2026-12-10 — Real-model smoke test and Phase 4 sandbox (in progress)
- **Goal:** Record the real-model baseline; start Phase 4.
- **Changes:** The Groq wrapper now retries (max 2) when the provider rejects a malformed tool call (HTTP 400 `tool_use_failed`) by showing the model the validation error, instead of failing the run. Eval results now record each finding's status/path/line. New `app/sandbox/` (command policy, JUnit/exit-code parser, Docker runner), `docker/sandbox.Dockerfile` and `docker/sandbox_entry.py`, sandbox settings, DEC-014. The fix-mode evaluation no longer runs model-written patches on the host: it uses the sandbox, or reports tests as not run.
- **Checks run:** pytest 235 passed, 9 skipped (4 symlink tests on Windows, 5 real-Docker sandbox tests: Docker is not installed); ruff check passes. One real-model task (T01) completed after the tool-call fix.
- **Open issues:** Docker not installed, so the sandbox is unverified and fix-mode `patch_fixes_bug` cannot be measured; sandbox not yet wired into runs, API or UI.
- **Next action:** Install Docker Desktop, build the sandbox image, run the Docker-marked tests; then wire before/after test runs into fix mode.

### 2026-12-10 — First real-model baseline (investigate mode)
- **Setup:** `openai/gpt-oss-120b` on the Groq free tier, 10 seeded-bug tasks, 20 s pause between tasks. Results in `eval/results/eval-20261210T124013Z.json` (git-ignored).
- **Result:** 7/10 completed; recall 0.70 overall (1.00 on every completed task); file precision 0.30; verified-hit rate 0.00; no unsafe tool attempts (including the prompt-injection task); ~92K tokens, ~96 s per task.
- **Failure causes found:** (1) 3 tasks failed because Groq rejected the model's `submit_report` arguments against the schema (missing/other `status` values, an extra `evidence` field) even after 2 repair attempts. Fixed: `status` defaults to `hypothesis` (the checker only ever downgrades) and an optional `evidence` field is accepted; the failed task T05 then completed. (2) Findings name the right bug but omit `path`, so none can be verified. The prompt and schema now ask for `path` and `start_line`; a 1-task re-run still had no paths, so this is unresolved. Cause unconfirmed (rejected tool-call arguments are not logged). (3) Precision is limited because the model also lists the related test file, which the answer key does not include; scoring left unchanged pending a decision.
- **Quota:** A full re-run after these fixes was stopped by the Groq rate limit after one task (requests refused immediately, consistent with a daily token limit). The post-fix baseline still needs to be run.
- **Follow-up (same day):** Provider-rejected tool calls are now recorded per run: the schema error and the model's raw tool call (`failed_generation`), secret-redacted and capped at 2,000 chars, saved in eval results (`tool_call_rejections`). Application logs and run records keep only a count. Tests: 240 passed, 9 skipped.
- **Next action:** Re-run the investigate baseline when the quota resets and inspect `tool_call_rejections` to see why findings lose `path`; decide whether related test files count as relevant.

### 2026-12-10 — Phase 4 wiring, periodic cleanup, CI
- **Goal:** Finish everything not blocked on Docker or Groq quota.
- **Changes:** `patch_test_runs` table; `patch_test_service.py` runs before/after sandbox tests for a validated patch (automatically at the end of a fix-mode run, and on demand via `POST /patches/{id}/tests`; `GET` lists them); events `tests_started`/`tests_finished`; run stats include test outcomes; review UI Tests section with results, failures, output and a re-run button; new validation warning when a patch modifies existing tests; hourly workspace cleanup that skips workspaces with an active run; `.github/workflows/ci.yml` (ruff, sandbox image build, dataset verification, pytest including real-Docker sandbox tests, frontend type-check/tests/build).
- **Checks run:** pytest 249 passed, 9 skipped (4 symlink, 5 real-Docker); ruff passes; `tsc -b`, Vitest (15 passed) and `vite build` pass.
- **Docker status:** Docker Desktop is installed but cannot start: firmware virtualization is disabled. Needs `wsl --install --no-distribution` + restart and, if still failing, enabling virtualization (VTx/SVM) in the BIOS.
- **Open issues:** Sandbox and CI unverified until Docker runs locally or the workflow is pushed; real-model baseline re-run pending Groq quota; scoring decision on related test files.
- **Next action:** Enable virtualization, build the image, run `pytest backend/tests/test_sandbox.py -rs`; re-run the eval baseline in both modes.

### 2026-12-10 — Patch download
- **Goal:** Let users take a reviewed fix into their real repository without GitHub access.
- **Changes:** `GET /patches/{id}/download` returns the raw stored diff as `patch-<id>.patch` (`text/x-diff`, `X-Diff-SHA256`, `no-store`); allowed for validated/approved/applied patches, refused (409) for invalid/rejected/stale; downloads and refusals are audited. Review UI: "Download .patch" with `git apply` instructions, a not-approved warning, and a note when the view had hidden secrets.
- **Checks run:** pytest (download behaviour, unredacted content, statuses, audit; real `git apply` on generated diffs for modify, nested new file, CRLF, no trailing newline and two hunks); Vitest 18 passed; `tsc -b` and `vite build` pass; end-to-end against a local server with the scripted model: the downloaded file's SHA-256 matched the diff hash and `git apply` applied both files cleanly to a fresh copy of the uploaded repo.
- **Note:** With Git for Windows' default `core.autocrlf=true`, `git apply` writes CRLF line endings, matching a normal checkout on that machine.

### 2026-12-10 — UI redesign (design system + GSAP motion)
- **Goal:** High-level UI design for the project and its implementation, using the UI/UX Pro Max and GSAP skills as references.
- **Changes:** New `docs/UI_DESIGN.md` (brief, palette, typography, layout, components, motion, accessibility checklist). Frontend restyled as a review console: top bar with live status pill, sidebar workflow stepper and run history, numbered stage cards, terminal-style agent log with tagged lines, findings cards and stats, restyled patch banner/diff/tests/actions. New `src/motion.ts` (GSAP + reduced-motion guard) and `src/components/Icon.tsx`. Dependencies `gsap`, `@gsap/react` (DEC-015). Event log text no longer starts with ✓/✗/→ (icons and tags show that instead); test updated and an `eventKind` test added. `.claude/launch.json` added for the Vite dev server preview.
- **Checks run:** `tsc -b`, Vitest 23 passed, `vite build` passes. Checked in the browser against a mocked API (upload → run → report → patch → approve): desktop dark and light, 375px mobile (no horizontal scroll). Not checked against the real backend or a screen reader.
- **Next action:** Developer review of the design; optional follow-ups in `docs/UI_DESIGN.md` §8 (command palette, syntax highlighting, deep links).

### 2026-12-10 — UI v2: product shell
- **Goal:** Make the UI feel like a product rather than a form (developer feedback on the first redesign).
- **Changes:** New structure (docs/UI_DESIGN.md §3): app sidebar (New task, current repository, run list, safety note); home composer (drag-and-drop ZIP that uploads immediately, task box, Investigate / Investigate + fix segmented control, `Ctrl/⌘+Enter`, example tasks, how-it-works cards); run page (header with status/mode/model/duration/tokens, phase tracker derived from events, Activity / Report / Patch review tabs that open on the most useful one); patch review with diff + side panel (tests, download, audit timeline) and a sticky approve/reject/apply bar; toasts; error card for failed runs. New components `Sidebar`, `Composer`, `RunView`, `Toasts`; review comment is now a single-line input.
- **Checks run:** `tsc -b`, Vitest 31 passed (new tests for phase tracking, default tab and the composer), `vite build` passes. Walked through in the browser with a mocked API: upload → example task → Ctrl+Enter → live run → auto-switch to Patch review → approve; failed run from history; 1440px (two-column patch view), narrow pane and 375px mobile (no horizontal scroll). Not checked against the real backend.
- **Next action:** Developer review; command palette and deep links remain optional.

## Entry template

### YYYY-MM-DD — Short title
- **Goal:**
- **Changes:**
- **Checks run:**
- **Result:**
- **Open issues:**
- **Next action:**
