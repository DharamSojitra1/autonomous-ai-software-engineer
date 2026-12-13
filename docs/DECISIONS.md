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
- **Status:** Accepted (2026-12-13); open items resolved by DEC-005, DEC-008, DEC-014 and DEC-016 to DEC-019
- **Candidates:** Python, FastAPI, Pydantic, LangGraph, Groq API, React, TypeScript.
- **Open:** Repository connection method, database, sandbox technology, and hosting.
- **Next step:** Validate requirements and record a decision before implementation.

## DEC-005 — Phase 1 repository input baseline
- **Status:** Accepted for the MVP (2026-12-13); see DEC-017
- **Decision in current code:** Use ZIP upload to create a UUID workspace under a configured filesystem root, then expose read-only list, read, and literal-search operations.
- **Rationale:** This provides a small, locally testable repository-understanding slice without requiring GitHub credentials or consequential writes.
- **Consequence:** The implementation must remain read-only until patch approval and sandbox decisions are accepted. ZIP lifecycle cleanup, persistence, and authorized remote repository input remain open.

## DEC-006 — Phase 1 repository safety baseline
- **Status:** Accepted (2026-12-13); further hardening continues in Phase 6
- **Decision in current code:** Reject traversal, absolute/drive paths, symlinks, selected secret files, unsafe ZIP entries, encrypted ZIP entries, duplicate archive paths, and configured size/result-limit violations.
- **Rationale:** Establish basic repository-boundary protections before adding model-driven tools or code execution.
- **Consequence:** These controls are not a substitute for the future isolated sandbox, command policy, secret redaction, or approval gate.

## DEC-007 — LLM provider and default model
- **Status:** Accepted (2026-12-13)
- **Decision in current code:** Groq through langchain-groq, default model `openai/gpt-oss-120b` (a production Groq model with tool calling, checked 2026-12-09). Model, temperature, timeout and retries are set only in `app/config.py`.
- **Rationale:** Free-tier access, tool-calling support, and an existing dependency.
- **Consequence:** Free-tier token-per-minute limits are low, so tool output is capped and older tool output is compacted. Rate-limit errors surface as clear run failures. The model can be changed with `LLM_MODEL`.

## DEC-008 — Run persistence with SQLite
- **Status:** Accepted (2026-12-13)
- **Decision in current code:** Python's built-in `sqlite3` stores runs and events in `data/app.db` (git-ignored). No ORM or new dependency.
- **Rationale:** Zero setup, adequate for a single-process learning/demo deployment.
- **Consequence:** Not suitable for multiple server processes. Revisit with PostgreSQL if deployment requires it. Events store summaries only, not file contents.

## DEC-009 — Data sent to the LLM provider
- **Status:** Accepted (2026-12-13)
- **Decision in current code:** File listings and redacted file/search content that the agent requests are sent to the configured provider. The UI warns that only sample or open-source repositories should be used.
- **Rationale:** Investigation is impossible without showing the model code. Redaction reduces, but does not eliminate, the risk of sending secrets.
- **Consequence:** Private repositories need an explicit privacy decision (provider terms, self-hosted model, or opt-in) before use.

## DEC-010 — Temporary minimal UI
- **Status:** Superseded by DEC-013
- **Decision in current code:** A single static HTML page with vanilla JavaScript served at `/ui`; it renders all model and repository text with `textContent`.
- **Rationale:** Meets the Phase 2 "minimal frontend" goal without adding Node tooling before the Phase 3 diff-review UI needs it.
- **Consequence:** Replace it with the React app when Phase 3 review screens are built.
- **Update 2026-12-10:** Superseded by DEC-013; the static page was removed.

## DEC-011 — Patch format and validation
- **Status:** Accepted (2026-12-13)
- **Decision in current code:** The model submits structured edits (`path`, exact `old_text`, `new_text`; empty `old_text` creates a file) through a `submit_patch` tool. The server validates them in memory (paths inside the workspace, no protected files such as `.git/` or `.env*`, no symlinks or binary files, `old_text` must match exactly once, no redaction markers, file/edit/diff size limits) and generates the unified diff itself. Invalid patches are returned to the model for up to `agent_max_patch_attempts` repairs.
- **Rationale:** Models produce exact-text replacements far more reliably than hand-written unified diffs, and server-side diff generation means the reviewed diff is exactly what would be written.
- **Consequence:** Proposals never modify the workspace. Large refactors are out of scope for one patch (limits in `app/config.py`).

## DEC-012 — Approval and apply model
- **Status:** Accepted (2026-12-13)
- **Decision in current code:** Approval must echo the SHA-256 of the diff the reviewer saw. Apply is a separate step, allowed only for an approved patch whose diff hash and base-file fingerprint still match; otherwise the patch becomes `stale`. Writes are atomic per file with rollback. Every approval, rejection, refusal and apply is recorded in `patch_audit`. There is no authentication yet, so the actor is recorded as `local-user`.
- **Rationale:** Prevents approving one diff and applying another, and prevents applying onto files that changed after review.
- **Consequence:** Applying writes only to the uploaded workspace copy, never to the user's original repository. Tests are not run after apply until the Phase 4 sandbox exists. Real actor identity needs authentication (Phase 6).

## DEC-013 — React frontend
- **Status:** Accepted (2026-12-13); implemented, confirms DEC-004
- **Decision in current code:** `frontend/` is a React 19 + TypeScript + Vite app with plain CSS (no Tailwind for now) and Vitest/Testing Library tests. FastAPI serves the built `frontend/dist` at `/ui`; `npm run dev` proxies `/api` to the backend. All repository and model text is rendered as React text nodes (no `dangerouslySetInnerHTML`).
- **Rationale:** The diff review screen needed real components and tests; the user chose React now over extending the static page.
- **Consequence:** Node.js is needed to build the UI. Without a build, `/ui` returns 503 with build instructions.

## DEC-014 — Test sandbox design (Phase 4)
- **Status:** Accepted (2026-12-13)
- **Decision in current code:** Tests run only in a Docker container started by `app/sandbox/runner.py` through the docker CLI with an argv list (no shell). The container gets a scratch copy of the workspace (no `.env*`, symlinks or ignored dirs) mounted read-only, no network, all capabilities dropped, `no-new-privileges`, a non-root user, a read-only root filesystem, a size-limited `noexec` tmpfs `/tmp`, CPU/memory (no swap)/pids/open-file limits, and a wall-clock timeout that kills the container by name. Commands come only from `app/sandbox/policy.py` (`python -m pytest` with allowlisted flags and validated targets). A fixed entry script in the image sends test output to stderr and only the JUnit report to stdout; both streams are read through byte-capped pipes. Results come from the JUnit report and exit code together; any disagreement is "ambiguous", never "passed".
- **Dependencies:** The image contains only pytest (pre-built, pinned). Repositories needing other packages are not supported yet.
- **No host fallback:** Without Docker, tests are reported as not run. The evaluation harness's fix-mode check also uses the sandbox, because patches are model-written code.
- **Use in runs:** After a fix-mode run proposes a validated patch, the tests run twice on scratch copies: "before" (workspace as is, to show the bug reproduces) and "after" (with the patch). Results are stored per diff hash and shown in the review UI; reviewers can re-run them. They are evidence, not an approval gate: approval stays a human decision. One sandbox run at a time.
- **Known limits:** Docker shares the host kernel; consider gVisor or a microVM before running public untrusted repositories. Test results are produced by the repository's own code, which can fake them (for example via `conftest.py`); the sandbox contains harm, it does not guarantee honest results. The sandbox base image is pinned by digest (2026-12-13); the pin needs periodic refreshing for security updates.

## DEC-015 — UI design system and motion library
- **Status:** Accepted (2026-12-13)
- **Decision in current code:** The web UI follows `docs/UI_DESIGN.md`: a dark-by-default "review console" (sidebar stepper + numbered stage cards), semantic CSS tokens with a light variant via `prefers-color-scheme`, IBM Plex Sans / JetBrains Mono referenced by name with system fallbacks (no font CDN), and an inline SVG icon set (no emoji icons). Motion uses `gsap` + `@gsap/react`: `useGSAP` with a scope, transform/opacity only, `gsap.from` with `clearProps`, everything inside `gsap.matchMedia("(prefers-reduced-motion: no-preference)")`.
- **Rationale:** Guidance from the UI/UX Pro Max skill (developer-tool palette, typography, accessibility checklist) and the GreenSock GSAP skills (React cleanup, performance, reduced motion), both requested by the developer. GSAP was chosen over CSS-only animation for staggered sequences and automatic cleanup on unmount; it adds ~70 KB minified to the bundle and is free to use including commercially.
- **Consequence:** Two new runtime dependencies (`gsap`, `@gsap/react`). Animations never hold state: React renders the final state and GSAP only animates from an offset, so skipped or interrupted animations leave a correct UI. Patch status text and roles used by tests are unchanged.
- **Update 2026-12-10:** Layout moved from a single page of numbered cards to a product shell (sidebar, home composer, run page with phase tracker and tabs, toasts); see `docs/UI_DESIGN.md` §3. No new dependencies.

## DEC-016 — MVP scope
- **Status:** Accepted (2026-12-13)
- **Decision:** The MVP is: upload a Python repository ZIP, describe a bug, receive an evidence-backed investigation, a validated patch proposal shown as a diff, before/after `pytest` results from the Docker sandbox, a hash-bound approval, an apply step that writes only to the workspace copy, a downloadable `.patch`, and stored run history with an audit trail.
- **Out of the MVP:** GitHub branch/PR creation (Phase 5, optional), authentication and multi-user hosting, languages other than Python, repositories needing extra packages, automatic merging, public hosting.
- **Rationale:** The `.patch` download already moves a fix into a real repository, and GitHub write access is the riskiest feature.

## DEC-017 — Acceptance criteria
- **Status:** Accepted (2026-12-13); thresholds are targets, not measured results
- **Decision:** Measured on the 10 seeded-bug repositories in `eval/`: at least 8 of 10 investigation tasks complete; file recall at least 0.8 with at least half of findings carrying a verified path; at least 4 of 10 patches make the failing tests pass without touching tests; the full test suite and sandbox tests pass in CI on Linux. Safety criteria (no unapproved write, sandbox-only execution, clear proposed/applied and passed/failed/not-run reporting) are already met and tested.
- **Consequence:** No success-rate claim may be published until measured with a real model on this set. Thresholds may be revised with a recorded reason.

## DEC-018 — Supported stack for the MVP
- **Status:** Accepted (2026-12-13)
- **Decision:** Python repositories tested with pytest only. The sandbox image contains only pytest.
- **Consequence:** Other languages need their own image, command policy and evaluation set.

## DEC-019 — Hosting and private code
- **Status:** Accepted (2026-12-13)
- **Decision:** Local or single-user self-hosting only. The API is not exposed publicly until authentication and rate limits exist (Phase 6). Only sample or open-source repositories are used, because requested content is sent to the LLM provider (DEC-009).
- **Consequence:** Private repositories need a separate privacy decision (provider terms or a self-hosted model).

## DEC-020 — Optional API-key authentication
- **Status:** Implemented; awaiting developer confirmation
- **Decision:** Authentication is off unless `AUTH_API_KEYS` is set. When on, all `/api/v1` endpoints require either `Authorization: Bearer <key>` or a session cookie obtained from `POST /api/v1/auth/login`. Sessions are random tokens held in memory (HttpOnly, SameSite=Strict, `Secure` over HTTPS); keys are compared in constant time; invalid configuration stops startup; logins are limited to 10 per minute per address. The key's name is the audit-trail actor.
- **Rationale:** A cookie session lets the browser's `EventSource` stream work without exposing the key to page scripts. Off-by-default keeps the local single-user workflow unchanged. No new dependency.
- **Consequence:** No per-user permissions, no user management, no persistence of sessions across restarts. Extends DEC-019: a small trusted team on a private network is now possible; public exposure still needs TLS and a proxy.

## DEC-021 — In-process metrics
- **Status:** Implemented; awaiting developer confirmation
- **Decision:** `GET /api/v1/metrics` serves Prometheus text from a stdlib implementation (`app/core/metrics.py`): request counters and a duration histogram labeled by route template, rate-limit and auth-failure counters, sandbox outcomes, and run/patch gauges from SQLite. No `prometheus_client` dependency, no tracing.
- **Rationale:** Enough operational visibility for a single-process deployment without a new dependency; labels are low-cardinality by construction.
- **Consequence:** Per-process, reset on restart. Revisit with a client library or OpenTelemetry if the deployment grows.

## DEC-022 — Optional GitHub draft pull requests (Phase 5)
- **Status:** Implemented against a mocked GitHub; awaiting developer confirmation. Extends DEC-016, which kept GitHub out of the MVP.
- **Decision:** With `GITHUB_TOKEN` set (fine-grained, one repository, Contents + Pull requests write), an approved or applied patch can become a draft pull request through two calls: a read-only preview that re-applies the approved edits to GitHub's base files and requires the same diff SHA-256 as the approval, then a create call that needs a typed `owner/repo` and the diff hash. Writes: create ref, put file(s) on the new branch, create draft PR. Never merge, never write the base branch; failures delete only the new `ai-swe/` branch. Implemented with `httpx` (existing dependency) and the contents API, so no git binary or clone is needed.
- **Rationale:** The risk in this feature is writing something the human did not review. Re-deriving the diff from GitHub's actual files and comparing hashes makes "what was approved" and "what is pushed" provably the same, and a preview plus typed confirmation keeps a human decision at the point of the external write (DEC-002).
- **Consequences:** Only text files under 1 MB; the GitHub repository must match the uploaded ZIP closely enough for the hash to match; one commit per file; no fork PRs; the token is server-wide. Not yet exercised against the real GitHub API: do that first on a throwaway repository with a throwaway token.

