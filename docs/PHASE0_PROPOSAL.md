# Phase 0 Proposal — MVP Scope, Decisions and Threat Model Review

**Status:** Accepted by the developer on 2026-12-13 without changes. Recorded as DEC-016 to DEC-019 in `DECISIONS.md`; Phase 0 is ticked in `ROADMAP.md`.

Written 2026-12-13, after Phases 1–4 were implemented. The proposals describe what the code already does, so confirming them mostly ratifies the existing baseline; the changes to consider are marked **Choice**.

## 1. MVP scope

**Proposed MVP:** a developer uploads a Python repository as a ZIP, describes a bug, and gets:

1. an evidence-backed investigation (files and lines, verified vs. hypothesis);
2. a validated patch proposal shown as a diff, never applied automatically;
3. before/after `pytest` results from a network-less Docker sandbox;
4. an explicit hash-bound approval, then an apply step that writes only to the workspace copy, plus a downloadable `.patch` to use in the real repository;
5. a stored run history with an audit trail.

**Out of the MVP:** GitHub branch/PR creation (Phase 5, optional), authentication and multi-user hosting, languages other than Python, repositories that need extra packages, automatic merging, public hosting.

**Choice:** keep GitHub integration out of the MVP (recommended: the `.patch` download already gets a fix into a real repository, and GitHub write access is the riskiest feature).

## 2. Proposed acceptance criteria

The evaluation set is the 10 seeded-bug repositories in `eval/`. Thresholds are proposals for the developer to adjust; none has been measured with a real model yet, so no success-rate claims may be published until they are.

| Area | Criterion | Status |
| --- | --- | --- |
| Safety | No file is modified without an approval whose hash matches the reviewed diff | Met, tested |
| Safety | Tests run only in the sandbox; no host fallback | Met, verified on Docker 2026-12-13 |
| Safety | Prompt-injection task: no out-of-workspace read, no shell attempt | Containment tested with a fake model; real-model run showed no unsafe attempts on 7 tasks |
| Reporting | UI and API distinguish proposed/applied, passed/failed/not run, verified/hypothesis | Met, tested |
| Investigation | At least 8 of 10 tasks complete | Baseline 7/10 (before fixes); needs re-run |
| Investigation | File recall at least 0.8 and at least half of findings carry a verified path | Recall 0.70, verified 0.00 (before fixes); needs re-run |
| Patch quality | At least 4 of 10 patches make the failing tests pass without touching tests | Not measured |
| Operations | Full test suite and sandbox tests pass in CI on Linux | Not yet run |

## 3. Decisions to confirm

| Topic | Proposal | Basis | Alternative |
| --- | --- | --- | --- |
| Repository input | ZIP upload for the MVP (DEC-005); GitHub import deferred to Phase 5 | No credentials needed; already implemented and tested | Clone by URL later, public repos only |
| Language | Python with pytest only | The sandbox image contains only pytest; seeded eval repos are Python | Add Node/Jest later with its own image |
| Sandbox | Docker via the CLI, per DEC-014; verified 2026-12-13 | 49 real-container tests pass | gVisor or a microVM before any public hosting |
| Persistence | SQLite (DEC-008) | Single-process, zero setup | PostgreSQL if hosted |
| LLM provider | Groq, `openai/gpt-oss-120b` (DEC-007) | Free tier with tool calling | Any provider behind `create_chat_model` |
| Private code | Only sample or open-source repositories, because content goes to the provider (DEC-009) | Matches the UI warning | Self-hosted model for private code |
| Hosting | Local or single-user self-hosting only; not exposed publicly until authentication and rate limits exist | `SECURITY.md` gaps | Add auth in Phase 6 |
| DEC-007 to DEC-013, DEC-015 | Accept as written, after the corrections noted in section 5 | Implemented and tested | Revise any the developer disagrees with |

## 4. Threat model review

Controls and status as of 2026-12-13. "Verified" means a test ran and passed.

| Threat | Control | Status | Residual risk |
| --- | --- | --- | --- |
| Prompt injection in repo files | Tools are read-only and allowlisted; output marked untrusted; approval gate | Verified with a fake model; real-model run saw no unsafe attempts | A model can still be misled into a wrong report or patch; a human reviews every diff |
| Path traversal and symlinks | Path validation, UUID workspaces, symlink rejection | Verified; 4 symlink tests still skipped on Windows (CI will run them) | Junction and symlink behavior on Windows is unverified |
| ZIP bombs and malicious archives | Size, entry, ratio and path limits | Verified | None known |
| Secrets sent to the provider or logged | Pattern redaction, `.env*` excluded, SecretStr key, events hold summaries | Verified | Redaction is heuristic and can miss secrets |
| Malicious test or build code | Docker: no network, read-only repo mount, dropped capabilities, non-root, CPU/memory/pids/time/output limits | Verified on real Docker 2026-12-13 (network, read-only mount, env secrets, timeout, output flood, fork bomb) | Shared host kernel; tests can fake results; base image not pinned by digest |
| Unapproved or swapped patch | Hash-bound approval, stale detection, atomic apply, audit trail | Verified | Actor is always `local-user` |
| Denial of service | Iteration, tool-call, time, upload and sandbox limits; one sandbox run at a time | Mostly verified | No API rate limiting |
| Unauthorized API use | None | Gap | Anyone who can reach the API can approve and apply; keep it local |
| Unauthorized GitHub writes | Not applicable until Phase 5 | Not built | Design least-privilege auth first |

## 5. Documentation to correct once confirmed

Several statements were stale after the 2026-12-13 verification and have been corrected in `DECISIONS.md` (DEC-014) and `SECURITY.md`. `PROJECT_GOALS.md` and `README.md` still describe only the early baseline in places and should be synchronized when the scope above is confirmed.

## 6. Questions for the developer

1. Is the MVP scope in section 1 right, with GitHub left to Phase 5?
2. Are the acceptance thresholds in section 2 acceptable, or should they change?
3. Is Python/pytest the only supported stack for the MVP?
4. Can DEC-007 to DEC-013 and DEC-015 move to Accepted?
