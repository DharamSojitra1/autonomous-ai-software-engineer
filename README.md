# Autonomous AI Software Engineer

An AI-assisted software engineering system that can inspect a code repository, investigate a developer task, propose code changes, generate or update tests, and verify changes in a controlled environment.

> **Project status:** Phase 1 in progress. A backend foundation and read-only repository understanding features are implemented; agent investigation, patch proposal, sandbox execution, and GitHub workflows remain planned.

## Current implementation status

The repository currently contains a FastAPI backend with:

- `GET /health` and `GET /` endpoints.
- Workspace creation under a configured workspace root.
- ZIP upload with archive validation and safe extraction.
- Workspace file listing, UTF-8 file reading, and literal code search.
- Path traversal, symlink, ignored-secret-file, archive, and size-limit protections.
- Pytest coverage for the implemented health, workspace, repository, upload, and security behavior.

The implementation is still intentionally read-only with respect to repository contents: there is no LLM investigation loop, patch application, sandboxed test runner, frontend, persistence layer, or GitHub integration.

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
