# Architecture

## Status

The implementation covers the FastAPI edge, workspaces and safe ZIP ingestion, read-only repository tools, the read-only LangGraph investigation agent, SQLite run persistence, SSE streaming, and a minimal UI. Fix-mode patch proposal, validation, hash-bound approval, apply and audit (Phase 3) and the React UI are implemented. Sandbox execution (Docker) and an optional GitHub draft-PR step (`services/github_service.py`, verified with a mocked GitHub only) are implemented.

Rendered diagrams of the implemented system (overview, agent graph, fix-mode sequence, patch lifecycle, sandbox boundary, data model) are in [`DIAGRAMS.md`](DIAGRAMS.md).

## Verified current slice

Current flow:

FastAPI app
  - health/root routes
  - workspace routes
    - workspace creation, info, delete, TTL cleanup
    - ZIP validation and extraction
    - read-only repository service
      - list files
      - read UTF-8 file (optional line range)
      - search literal text
      - secret redaction on returned text

  - run routes (POST /runs, GET /runs/{id}, /events, /stream (SSE), /cancel)
    - run service: background thread pool, cancel flags, SQLite runs + events
      - LangGraph investigation graph (app/agent/graph.py)
          plan -> agent <-> tools -> (summarize) -> finalize
          fix mode: finalize -> propose_agent <-> tools -> validate_patch (repair loop)
        - LLM wrapper (app/agent/llm.py): Groq, central config, fake for tests
        - tool registry (app/tools/registry.py): Pydantic-validated read-only tools
        - report verification (app/agent/report.py): evidence-checked findings
  - patch routes (GET /runs/{id}/patches, /patches/{id}, /diff, /download, /audit; POST /validate, /approval, /apply)
    - patching (app/patching/patches.py): in-memory validation, unified diff, atomic apply with rollback
    - patch service: revalidation (stale detection), approval bound to diff hash + base fingerprint, audit
    - patch test service: before/after test runs in the sandbox (GET/POST /patches/{id}/tests)
      - sandbox (app/sandbox/): command policy, Docker runner (no network, read-only copy, limits), JUnit + exit-code parser
  - /ui: React app built from frontend/ (frontend/dist)

Limits (iterations, tool calls, wall-clock time, cancellation) are enforced in code before each model call. A finding is kept as "verified" only if a tool returned that file's content during the run. Workspaces live on the filesystem; runs and events live in data/app.db.

## Logical flow

```text
React + TypeScript Workspace
          |
          v
       FastAPI
          |
          v
 Task / Run Service ---- Persistence (to be selected)
          |
          v
 LangGraph Workflow
   |        |         |
   |        |         +--> Approval / Pause / Resume
   |        +------------> LLM provider (Groq initially, if suitable)
   +---------------------> Policy-controlled tool registry
                                 |
                 +---------------+----------------+
                 |               |                |
             Repository       Patch / Diff     Test Runner
             read/search      generation      isolated sandbox
                 |               |                |
                 +---------------+----------------+
                                 |
                                 v
                       Results / Audit Trail
                                 |
                                 v
                         UI + Optional PR
```

## Core workflow stages

1. **Validate task:** authenticate the user, validate request size and repository permissions.
2. **Inspect:** list allowed files and gather repository metadata using read-only tools.
3. **Plan:** produce a bounded task plan with explicit goals and stop conditions.
4. **Investigate:** search files, inspect relevant code and tests, and collect evidence.
5. **Propose:** generate a patch and test changes; do not apply them silently.
6. **Approve:** show a diff and require explicit user approval before writing changes.
7. **Execute tests:** run only permitted commands in an isolated, resource-limited environment.
8. **Verify:** collect exit codes, logs, test counts, and changed-file information.
9. **Report:** summarize findings, modifications, test outcomes, uncertainty, and next steps.
10. **Optional GitHub action:** only after explicit authorization, prepare a branch or pull request.

## Design principles

- Keep repository access and command execution in application-controlled tools.
- Use the LLM for interpretation and planning, not as the security boundary.
- Enforce permissions, path restrictions, timeouts, output limits, and network policy outside the prompt.
- Persist task state only as needed; define retention and secret-redaction behavior.
- Make tool calls and state transitions observable without logging secrets or unnecessary source contents.
- Support cancellation and bounded execution.
