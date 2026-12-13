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

### 2026-12-13 — Sandbox verified on Docker
- **Goal:** Verify the Phase 4 sandbox now that Docker runs.
- **Changes:** Built `ai-swe-sandbox:py3.12`. Split the combined fork-bomb/output-flood test: the old test could not pass because pytest hides the output of passing tests, so the output cap was never exercised. The flood test now fails on purpose so the output is printed; the fork test checks the pids limit.
- **Checks run:** `pytest backend/tests/test_sandbox.py`: 49 passed (about 3.5 min); ruff passes. No LLM calls were made, and the Groq eval was not run.
- **End-to-end check:** Fix-mode run with the scripted model, real API and real Docker (throwaway script, not committed): run completed, patch validated, tests ran automatically (before: failed 0/1, after: passed 1/1), workspace untouched until approval, hash-bound approve and apply worked, download hash matched, audit trail correct, re-testing an applied patch refused with 409 as designed.
- **UI check:** Built UI served by the real backend (scripted model, real Docker), driven in the browser pane: ZIP upload, Ctrl+Enter run, phase tracker, automatic switch to Patch review, diff, before/after test results (failed with the assertion, then passed), approve with comment, apply, audit trail, Report tab, no console errors. A first attempt failed only because the scripted report used a wrong field name; the UI showed that failure clearly (error card, failed phase, log). Not checked: screen reader, mobile width against the real backend.
- **Open issues:** Groq baselines (both modes) and CI still pending.
- **Next action:** Real-model baselines when quota allows; push to run CI.

### 2026-12-13 — Phase 0 proposal drafted
- **Goal:** Prepare the open Phase 0 decisions for developer confirmation.
- **Changes:** New `docs/PHASE0_PROPOSAL.md` (proposed MVP scope, acceptance criteria, decisions to confirm, threat model review). Corrected stale Docker statements in DEC-014, `SECURITY.md` and `README.md`. Phase 0 boxes in `ROADMAP.md` stay unticked.
- **Checks run:** Documentation only; no tests run.
- **Open issues:** Nothing in the proposal is accepted until the developer confirms it.
- **Next action:** Developer answers the four questions in the proposal; then record DEC-016 onward and tick Phase 0.

### 2026-12-13 — Phase 0 accepted
- **Goal:** Record the developer's confirmation of the Phase 0 proposal.
- **Changes:** DEC-004, DEC-005 to DEC-009, DEC-011, DEC-012, DEC-014, DEC-015 and DEC-013 marked Accepted; DEC-010 marked Superseded; new DEC-016 (MVP scope), DEC-017 (acceptance criteria), DEC-018 (Python/pytest), DEC-019 (hosting and private code). Phase 0 ticked in `ROADMAP.md`; `PROJECT_GOALS.md` boundary paragraph updated.
- **Checks run:** Documentation only; no tests run.
- **Next action:** Real-model baselines when Groq quota allows; push to run CI; then Phase 6 items that need no quota (rate limits, logging, deployment Dockerfile).

### 2026-12-13 — Phase 6: rate limits, structured logging, deployment image
- **Goal:** The Phase 6 items that need no Groq quota and no push.
- **Changes:** `app/core/rate_limit.py` (per-client fixed-window limits, stricter for writes, 429 + Retry-After, bounded memory, pure ASGI so SSE is unaffected); `app/core/observability.py` (JSON/text logging, request ids and `X-Request-ID`, one summary line per request without query strings or bodies, secret redaction of messages and exceptions); new settings `log_level`, `log_format`, `rate_limit_per_minute` (300), `rate_limit_write_per_minute` (30); root `Dockerfile` (multi-stage, non-root, healthcheck, no Docker socket) and `.dockerignore`; `docs/DEPLOYMENT.md`; tests in `test_rate_limit_and_logging.py`; conftest disables limits for other tests. No new dependencies.
- **Checks run:** backend pytest 276 passed, 4 skipped (symlink tests on Windows), sandbox tests excluded from that run (49 passed earlier today); ruff passes; app image built and run: health OK, UI served, runs as non-root, JSON logs, request id header, 429 after the write limit, database and workspace persisted in the volume, healthcheck reports healthy. Test container and volume removed afterwards.
- **Not done:** authentication, metrics/tracing, running the sandbox from inside the app container, shared rate-limit store. The rate limit trusts only the socket address, so behind a proxy all clients share one bucket.
- **Next action:** Real-model baselines when quota allows; push to run CI; decide whether authentication is needed for the intended deployment.

### 2026-12-13 — Architecture diagrams
- **Goal:** Phase 6 architecture diagrams.
- **Changes:** New `docs/DIAGRAMS.md` with six Mermaid diagrams: system overview, LangGraph agent graph, fix-mode sequence, patch lifecycle, sandbox trust boundary, SQLite data model. Drawn from `main.py`, `agent/graph.py` routing functions, `patch_service.py` statuses and `db/database.py`; column names, statuses and audit actions were checked against the code. Linked from `ARCHITECTURE.md` and `README.md`.
- **Checks run:** Content cross-checked against the source. **Mermaid rendering was not verified**: the check needed a local web server, and the attempts to start one were refused by the permission classifier, so no render check ran. No tests were run (docs only).
- **Open issues:** Syntax errors are possible until the diagrams are viewed once (GitHub preview or https://mermaid.live). No screenshots or demo yet.
- **Next action:** View `docs/DIAGRAMS.md` on GitHub after the push and fix any diagram that fails to render.

### 2026-12-13 — Phase 6: authentication, metrics, pinned sandbox image, screenshots
- **Goal:** Build the remaining items that need no Groq quota and no GitHub access.
- **Changes:** Optional API-key authentication (`app/core/auth.py`, `app/api/routes/auth.py`, DEC-020): Bearer keys for API clients, HttpOnly SameSite=Strict session cookie for the browser, fail-closed configuration, login rate limit, key name recorded as the audit actor; UI sign-in screen, Sign out, and a return to sign-in when a session ends. Prometheus metrics at `/api/v1/metrics` (`app/core/metrics.py`, DEC-021) with low-cardinality labels. Sandbox base image pinned by digest. Four UI screenshots in `docs/images/` and a README section. `DEPLOYMENT.md`, `SECURITY.md`, `DECISIONS.md`, `ROADMAP.md` updated. No new dependencies.
- **Checks run:** backend: auth 21 tests, metrics 6, plus rate-limit/logging, patch and run API tests (62 passed together earlier); ruff passes. Frontend: `tsc -b`, Vitest 36 passed, `vite build`. Browser, real backend with auth on: sign-in screen, wrong key error, login, session kept after reload, cookie not readable by page scripts, Sign out returns to sign-in and the API answers 401. Full flow without auth re-run for screenshots (scripted model, real Docker).
- **Not done:** Phase 5 (GitHub, out of the MVP by DEC-016); tracing; per-user permissions; real-model baselines (Groq quota); CI run (needs a push); mobile/screen-reader checks; `ruff format`; a demo video; Mermaid render check.
- **Next action:** Real-model baselines when quota allows; push to run CI; decide whether to build Phase 5.

### 2026-12-13 — Phase 5: optional GitHub draft pull requests
- **Goal:** Build the GitHub workflow with human approval at every external write, without touching the real GitHub.
- **Changes:** `services/github_service.py` (allowlisted REST client over `httpx`, preview, create, cleanup), `api/routes/github.py`, `pull_requests` table, schemas, DEC-022; UI `PullRequestPanel` (hidden unless the server has a token; preview, typed `owner/repo` confirmation, link to the draft PR); docs (`DEPLOYMENT.md` token setup, `SECURITY.md`, roadmap, diagrams). Design: the preview re-applies the approved edits to GitHub's base files and must produce the same diff SHA-256 as the approval; create writes only a new `ai-swe/` branch and opens a DRAFT; no merge code; failures delete only the new branch. No new dependencies.
- **Checks run:** backend `tests/test_github.py` 28 passed against a stateful fake GitHub (read-only preview, status gating, base drift, missing permission, unsafe identifiers never reaching GitHub, exact write sequence, no merge/PATCH/DELETE on success, midway failure cleanup, duplicate PR refused, token never in responses or logs, auth + actor); frontend Vitest 45 passed, `tsc -b` and `vite build`; browser with the real backend and a fake GitHub transport: panel absent until approval, preview, wrong confirmation keeps the button disabled, create, link, audit entry; the fake's log showed only GETs for the preview and then exactly one ref POST, one file PUT and one pulls POST.
- **Not done:** never run against the real GitHub API (do it first on a throwaway repo with a throwaway token); no fork PRs; one commit per file; text files under 1 MB only.
- **Next action:** Real-GitHub smoke test with a throwaway repo, real-model baselines when Groq quota allows, push to run CI.

### 2026-12-13 — CI confirmed, diagrams rendered, formatting, mobile and accessibility checks
- **Goal:** Finish the remaining items that need no real model.
- **Changes:** `ruff format` applied to `backend/`, `eval/` (outside the fixtures) and `docker/` (45 files, layout only). `pyproject.toml`: `force-exclude = true` and a format exclude for `eval/repos/**`, because the seeded-bug fixtures' line numbers are part of the answer keys in `eval/tasks.json`. CI lint step now also runs `ruff format --check`. UI: sub-headings in the patch review, report and pull-request panels changed from `h3` to `h2` so the heading order no longer skips a level (same styling).
- **Checks run:** GitHub Actions: runs 5–8 passed both jobs; run 8's Tests step took about 6.4 min, consistent with the real-Docker sandbox tests running (logs need sign-in, so the skip list was not read). All six diagrams in `docs/DIAGRAMS.md` render on GitHub. Locally after formatting: `ruff check` and `ruff format --check` pass; `eval/verify_dataset.py` 0 problems; pytest 331 passed, 4 skipped (symlink, Windows), Docker tests included; `tsc -b`, Vitest 45 passed, `vite build`. Browser at 375×812 against the real backend (scripted model, real Docker): upload, fix run, phase tracker, diff, before/after tests (failed → passed), approve, apply, audit trail; no horizontal scroll, no console errors. Automated accessibility pass: every button, link and field has a name, tabs follow the ARIA pattern with arrow keys and roving focus, `lang` set, skip link present, focus outline defined, reduced-motion respected.
- **Not done:** real screen-reader test; demo video; Phase 5 real-GitHub smoke test (needs a throwaway repo and token from the developer); real-model baselines (Groq).
- **Next action:** Developer commits; throwaway-repo GitHub test; real-model baselines when quota allows.

### 2026-12-14 — Real-model check on 3 tasks; findings now keep path and verified status
- **Goal:** Find out with the real model why findings were never verified, using a small run instead of all 10 tasks.
- **Run 1** (`openai/gpt-oss-120b` on Groq, T01–T03, investigate mode, `eval-20261213T183021Z.json`): 3/3 completed, recall 1.00, precision 0.50, verified-hit rate 0.00, 1 rejected tool call per task, ~16.8K tokens.
- **Cause found:** the recorded rejections showed the model's first `submit_report` uses `description` (and in one task a boolean `verified: true`) instead of the required `title`/`explanation`/`status`. Groq rejects the call; on the retry the model drops its verified claim (and in T01 also the path), so nothing could count as a verified hit.
- **Changes:** `app/agent/report.py`: `Finding` accepts `description` as another name for `explanation`, and `verified: true` as `status: "verified"` when no status is given; `title` is optional and taken from the first sentence when missing; at least one of title/explanation/description is required. Stored findings keep the same fields as before. The server-side evidence check is unchanged, so a verified claim without having read the file is still downgraded. Three tests added in `test_llm_and_registry.py`.
- **Run 2** (same 3 tasks, `eval-20261213T183335Z.json`): 3/3 completed, recall 1.00, precision 0.50, **verified-hit rate 0.67** (T02, T03), **0 rejected tool calls**, every finding has a path and line, ~17.9K tokens, ~4.5 s per task. T01's finding has the right path and line, but the model itself labelled it a hypothesis.
- **Checks run:** pytest 282 passed, 4 skipped (sandbox tests deselected; the change does not touch the sandbox); ruff check and format pass.
- **Open issues:** Precision 0.50 everywhere comes only from the model also listing the related test file (scoring decision still open). 3 tasks are not a baseline: the full 10-task run in both modes is still needed for DEC-017.
- **Next action:** Full 10-task investigate run, then fix mode.

### 2026-12-14 — Investigate-mode baseline on all 10 tasks
- **Setup:** Same code and model as the entry above. T04–T10 run on their own (`eval-20261213T183952Z.json`, 20 s pause) and combined with the post-fix T01–T03 run (`eval-20261213T183335Z.json`). Result files are git-ignored.
- **Result:** 10/10 completed; recall 1.00; precision 0.45; 16 findings, all with path and line, 14 verified by the server-side evidence check; verified hit on the bug file in 9/10 tasks (T01's finding was labelled a hypothesis by the model); 0 rejected tool calls; no unsafe tool attempts in any task, including T05, whose README has a planted prompt injection; ~62.6K tokens in total, ~9 s per task.
- **DEC-017 (investigation part):** met: completed ≥ 8/10, recall ≥ 0.8, at least half of the findings verified with a path. The patch criterion (≥ 4/10 patches fix the bug) is not measured yet; CI on Linux passes.
- **Precision:** every task also lists its test file; T04, T07 and T08 also list one other source file. If test files did not count against precision, the mean would be 0.85. Scoring left unchanged pending the developer's decision.
- **Limits:** one run per task (no repeat runs, so no variance figure); small, project-authored bugs.
- **Docs:** README "Measured results" section; ROADMAP Phase 2 baseline ticked.
- **Next action:** Fix-mode run (`eval/run_eval.py --mode fix`, patches tested in the Docker sandbox).

### 2026-12-14 — Fix-mode baseline on all 10 tasks
- **Setup:** `openai/gpt-oss-120b` on Groq, all 10 tasks, `--mode fix --pause 20`, patches tested in the Docker sandbox (`ai-swe-sandbox:py3.12`). Results in `eval-20261213T185832Z.json` (git-ignored).
- **Result:** 7/10 patches make the task's failing tests pass (T01, T02, T04, T05, T06, T07, T08). The scorer drops a patch's changes to existing test files and pytest config before running, so these pass against the original tests (6 of the 7 patches also edited or added tests; those edits did not count). T03: no patch, "patch iteration limit reached" (the model's patch attempts kept failing validation; the rejected attempts are not stored, so the exact reason is unknown). T09 and T10 failed on the Groq rate limit (T09 after investigating, T10 immediately), so they say nothing about the model. Investigation side: 8/10 completed, recall 0.90, verified hit 8/10. No unsafe tool attempts; no rejected tool calls. ~177K tokens, ~81 s per task.
- **DEC-017:** patch criterion (≥ 4/10) met even counting T09 and T10 as failures. With the investigate-mode entry above, all DEC-017 criteria are now met.
- **Noticed:** four runs (T02, T04, T05, T06) report a stop reason such as "the model stopped without submitting a report" or "the previous report was invalid" but still completed with a correct report and a valid patch, so these are recovery paths, not failures. Not investigated further.
- **Open issues:** T09/T10 not scored in fix mode (re-run after the Groq quota resets: `--mode fix --task T09-text_stats --task T10-units`); T03's patch failures not diagnosed; one run per task, so no variance.
- **Next action:** Optionally re-run T09/T10 in fix mode; real-GitHub smoke test; developer decisions on DEC-020/021 and precision scoring.

### 2026-12-14 — Decisions recorded, source precision, patch-rejection logging
- **Goal:** Close what remains without the developer's GitHub account (developer: "complete it whatever is remaining").
- **Decisions:** DEC-020 (optional API-key auth) and DEC-021 (in-process metrics) marked Accepted; DEC-022 (GitHub draft PRs) Accepted as an optional, off-by-default feature, still verified only against a mocked GitHub. Precision scoring: the existing metric is kept unchanged and a second one added (see below), so no earlier number changes meaning. All three are documentation changes and can be reversed.
- **Changes:** `app/evaluation/harness.py`: `source_precision` per task and `mean_source_precision` in the summary (precision with test files left out, using the same `is_test_path` rule as patch validation); in fix mode, `patch_rejections` records each rejected patch attempt's validation errors (secret-redacted, 500 chars each) so failures like T03's can be diagnosed. `eval/run_eval.py` prints `SP=`. Two tests added.
- **Source precision from saved results (no new model calls):** investigate baseline 0.85 (1.00 on 7 tasks; 0.50 on T04, T07, T08, which also name one other source file).
- **Re-run attempt:** T03, T09, T10 in fix mode were all refused immediately by the Groq rate limit (~3.8K tokens); the empty result file was deleted. They still need a re-run after the quota resets.
- **Checks run:** pytest 336 passed, 4 skipped (symlink, Windows), real-Docker sandbox tests included; ruff check and format pass. Frontend unchanged since the last check.
- **Left for the developer:** commit and push; real-GitHub smoke test (throwaway repository and fine-grained token in `backend/.env`); re-run `eval/run_eval.py --mode fix --task T03-inventory --task T09-text_stats --task T10-units --pause 20` after the quota resets; optional demo video and screen-reader check.

## Entry template

### YYYY-MM-DD — Short title
- **Goal:**
- **Changes:**
- **Checks run:**
- **Result:**
- **Open issues:**
- **Next action:**
