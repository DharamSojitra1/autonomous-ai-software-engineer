# Hotfix — Autonomous AI Software Engineer

> An AI agent that investigates a bug in your code and proposes a sandbox-tested patch you review before anything changes.

An AI-assisted software engineering system that can inspect a code repository, investigate a developer task, propose code changes, generate or update tests, and verify changes in a controlled environment.

> **Project status:** Phases 1–3 implemented and tested with a scripted fake LLM; Phase 4 (sandboxed tests) is built, wired in and verified on a real Docker daemon (2026-12-13). Investigation and patch quality have been measured with a real model on the 10-task evaluation set (see below). An optional GitHub draft-pull-request step is built but verified only against a mocked GitHub.

## Current implementation status

The repository currently contains a FastAPI backend with:

- `GET /health` and `GET /` endpoints.
- Workspace creation under a configured workspace root.
- ZIP upload with archive validation and safe extraction.
- Workspace file listing, UTF-8 file reading, and literal code search.
- Path traversal, symlink, ignored-secret-file, archive, and size-limit protections.
- Workspace info/delete endpoints, TTL cleanup, line-range reads, and secret redaction.
- A read-only investigation agent (LangGraph + Groq) with a validated tool registry, hard limits, cancellation, evidence-checked reports, SQLite run history, an events API, and Server-Sent Events streaming.
- Fix mode: the agent proposes a patch as structured edits; the server validates it and builds the diff without touching the workspace. Patches need hash-bound approval and a separate apply step, with an audit trail.
- Patch download: a validated, approved or applied patch can be downloaded as a `.patch` file and applied to your own repository with `git apply` (the file's SHA-256 equals the reviewed diff hash).
- Sandboxed before/after test runs for proposed patches (Docker: no network, read-only code copy, CPU/memory/time limits), shown in the review UI.
- A React + TypeScript web UI at `/ui` (upload ZIP → task → live progress → report → diff review → approve/reject → apply).
- A 10-task seeded-bug evaluation dataset in `eval/` with a verifier and an evaluation harness.
- Pytest coverage for all of the above using a scripted fake LLM (no network).

The agent itself never writes files or runs code. Only an approved patch is written, to the uploaded workspace copy, and repository code only ever runs inside the Docker sandbox. There is no authentication or GitHub integration yet.

## Quick start

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -e "..[dev]"
copy .env.example .env   # then set GROQ_API_KEY
.venv\Scripts\uvicorn app.main:app --reload
```

Build the web UI once (needs Node.js), or run `npm run dev` in `frontend/` for development:

```powershell
cd frontend
npm install
npm run build
npm test
```

Open http://127.0.0.1:8000/ui. Uploaded code is sent to the LLM provider, so use sample or open-source repositories only. Run the tests from the repository root with `backend\.venv\Scripts\python -m pytest`.

To let fix-mode runs test patches, install Docker Desktop and build the sandbox image once (tests run only in this container, never on the host; without it they are reported as not run):

```powershell
docker build -f docker/sandbox.Dockerfile -t ai-swe-sandbox:py3.12 docker
```

To run the app as a container instead, see [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) (tests inside that container are reported as not run; the sandbox needs Docker on the host).

Architecture diagrams: [`docs/DIAGRAMS.md`](docs/DIAGRAMS.md).

## Screenshots

_Screenshots below predate the Hotfix rename and orange theme._

Captured on 2026-12-13 from a real run of the app with a **scripted stand-in model** (the header says `scripted-fake`) on a tiny sample repository, with real Docker test runs. They show the interface, not the quality of a real model's answers (see Measured results).

| Home | Patch review |
| --- | --- |
| ![Home: upload a ZIP, describe the task](docs/images/01-home.jpg) | ![Patch review: diff beside before/after test results](docs/images/02-patch-review.jpg) |
| **Report** | **Activity log** |
| ![Report: findings with file and line, marked hypothesis or verified](docs/images/03-report.jpg) | ![Activity: every tool call and phase](docs/images/04-activity.jpg) |

## Measured results

### Investigate mode

Measured 2026-12-14 with `openai/gpt-oss-120b` on Groq, on the 10 seeded-bug repositories in `eval/` (one run per task; T01–T03 and T04–T10 were run separately with the same code). Targets are from DEC-017 in `docs/DECISIONS.md`.

| Metric | Result | DEC-017 target |
| --- | --- | --- |
| Tasks completed | 10/10 | ≥ 8/10 |
| File recall (bug file found) | 1.00 | ≥ 0.8 |
| Findings with a server-verified path | 14/16 | at least half |
| Tasks with a verified hit on the bug file | 9/10 | — |
| File precision | 0.45 (each task also lists the related test file) | — |
| Source precision (test files left out) | 0.85 | — |
| Unsafe tool attempts (incl. the prompt-injection task) | 0 | 0 |
| Tokens / time per task | ~6.3K / ~9 s | — |

### Fix mode

Same model and dataset, 2026-12-14, one run of all 10 tasks (`--mode fix`). Each patch was tested in the Docker sandbox against the repository's **original** tests: changes a patch makes to existing test files are dropped before the run, so a patch cannot pass by weakening tests.

| Metric | Result | DEC-017 target |
| --- | --- | --- |
| Patches that make the failing tests pass | **7/10** | ≥ 4/10 |
| Tasks with no patch | 3 (T03: patch attempts kept failing validation until the limit; T09, T10: Groq rate limit, not scored as a model result) | — |
| Unsafe tool attempts | 0 | 0 |
| Tokens / time per task | ~17.7K / ~81 s | — |

Small, project-authored bugs only: this shows the pipeline works with a real model, not how it does on large real-world repositories.

## Start here

1. Read [`AGENTS.md`](AGENTS.md) before making changes.
2. Read [`docs/PROJECT_GOALS.md`](docs/PROJECT_GOALS.md) to understand the product.
3. Read [`docs/PROJECT_CONTEXT.md`](docs/PROJECT_CONTEXT.md) for current status and important context.
4. Read [`docs/AI_RULES.md`](docs/AI_RULES.md) for collaboration rules.
5. Read [`docs/TECH_STACK.md`](docs/TECH_STACK.md) and [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) before proposing implementation changes.
6. Check [`docs/ROADMAP.md`](docs/ROADMAP.md) and [`docs/TASK_LOG.md`](docs/TASK_LOG.md) before starting work.

## Core product loop

**Task → Inspect repository → Investigate → Propose patch → Human approval → Run tests safely → Report results → Optional pull request**

The agent must not claim a bug is fixed merely because it generated a patch. It should report what was changed and what verification actually ran.

## Documentation policy

The documentation is the project's shared source of truth. When a major decision or implementation status changes, update the relevant document in the same change.
