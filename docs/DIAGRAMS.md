# Architecture Diagrams

Diagrams of the implemented system (as of 2026-12-13), drawn from the source: `backend/app/main.py`, `agent/graph.py`, `services/`, `patching/`, `sandbox/` and `db/database.py`. They are written in [Mermaid](https://mermaid.js.org/), which GitHub renders in Markdown. The GitHub step is optional and was verified only against a mocked GitHub.

## 1. System overview

```mermaid
flowchart LR
    user([Developer])

    subgraph browser["Browser"]
        ui["React + TypeScript UI<br/>served at /ui"]
    end

    subgraph api["FastAPI backend"]
        mw["Middleware<br/>request id + logging, rate limit, optional auth"]
        routes["Routes<br/>workspaces, runs, patches, health"]
        wsvc["workspace_service<br/>ZIP validation, TTL cleanup"]
        rsvc["run_service<br/>thread pool, cancel, SSE events"]
        psvc["patch_service<br/>validate, approve, apply, audit"]
        tsvc["patch_test_service<br/>before / after tests"]
        agent["LangGraph agent<br/>investigate + propose"]
        tools["Tool registry<br/>list_files, read_file, search_code"]
        patching["patching<br/>validation, diff, atomic apply"]
        sandbox["sandbox runner<br/>command policy, JUnit parser"]
    end

    subgraph storage["Local storage"]
        fs[("Workspaces<br/>filesystem, UUID dirs")]
        db[("SQLite<br/>runs, events, patches,<br/>audit, test runs")]
    end

    llm["LLM provider<br/>Groq, tool calling"]
    docker["Docker container<br/>no network, read-only copy,<br/>CPU / memory / pids / time limits"]
    gh["GitHub<br/>new branch + draft PR, optional, needs token"]

    user --> ui --> mw --> routes
    routes --> wsvc --> fs
    routes --> rsvc --> agent
    routes --> psvc --> patching
    routes --> tsvc --> sandbox
    agent --> tools --> fs
    agent -->|redacted code| llm
    rsvc --> db
    psvc --> db
    tsvc --> db
    patching --> fs
    sandbox -->|docker CLI, argv list| docker
    routes -. SSE events .-> ui
    routes --> ghsvc["github_service<br/>preview, then create draft PR"]
    ghsvc -->|allowlisted REST calls| gh
    ghsvc --> db
```

## 2. Agent graph (LangGraph)

Routing is taken from the `after_*` functions in `agent/graph.py`. Every transition to `agent` or `propose_agent` first checks iteration, tool-call and time limits in code. `cancelled` is reached when the cancel flag is set.

```mermaid
flowchart TD
    start([START]) --> plan["plan<br/>write a short investigation plan"]
    plan -->|run still active| agent["agent<br/>choose a read-only tool or submit report"]
    plan -->|failed| done([END])

    agent -->|tool calls| tools["tools<br/>validated, size-capped, read-only"]
    agent -->|submit_report| finalize["finalize<br/>check evidence, downgrade unproven<br/>findings to hypotheses"]
    agent -->|limit reached or no tool call| summarize["summarize<br/>force a report"]
    agent -->|cancel flag| cancelled["cancelled"]

    tools -->|investigate phase| agent
    tools -->|propose phase| propose["propose_agent<br/>submit_patch with exact-text edits"]
    tools -->|cancel flag| cancelled

    summarize --> finalize
    finalize -->|investigate mode, report ok| done
    finalize -->|fix mode, report ok| propose
    finalize -->|invalid report, one retry| summarize

    propose -->|submit_patch| validate["validate_patch<br/>in memory, server-built diff"]
    propose -->|read-only tool calls| tools
    propose -->|cancel flag| cancelled

    validate -->|errors, attempts left| propose
    validate -->|valid, or attempts exhausted| done
    cancelled --> done
```

## 3. Fix-mode run, end to end

```mermaid
sequenceDiagram
    actor Dev as Developer
    participant UI as React UI
    participant API as FastAPI
    participant Run as run_service
    participant Agent as LangGraph agent
    participant LLM as Groq
    participant WS as Workspace files
    participant PT as patch_test_service
    participant SB as Docker sandbox
    participant DB as SQLite
    participant GH as GitHub (optional)

    Dev->>UI: Upload repository ZIP
    UI->>API: POST /workspaces (ZIP)
    API->>WS: Validate and extract safely
    Dev->>UI: Describe bug, choose Investigate + fix
    UI->>API: POST /runs
    API->>Run: start in background thread
    UI->>API: GET /runs/id/stream (SSE)

    loop Investigate (bounded)
        Agent->>LLM: Plan / next step
        Agent->>WS: list_files, read_file, search_code (redacted)
        Run->>DB: store event
        Run-->>UI: event
    end
    Agent->>Agent: Verify report evidence

    loop Propose (up to 3 attempts)
        Agent->>LLM: submit_patch edits
        Agent->>Agent: Validate in memory, build diff and SHA-256
    end
    Run->>DB: store patch (validated)

    Run->>PT: run before / after tests
    PT->>SB: pytest on copy of workspace (before)
    PT->>SB: pytest on copy with patch applied (after)
    PT->>DB: store results
    Run-->>UI: run finished, patch ready

    Dev->>UI: Review diff and test results
    UI->>API: POST /patches/id/approval (diff SHA-256)
    API->>DB: audit: approved
    UI->>API: POST /patches/id/apply
    API->>WS: Re-validate, atomic write with rollback
    API->>DB: audit: applied
    Dev->>UI: Download .patch for git apply
    opt GitHub configured
        UI->>API: POST /patches/id/pull-request/preview (read-only)
        API->>GH: read base files, re-derive diff, compare SHA-256
        Dev->>UI: Type owner/repo to confirm
        UI->>API: POST /patches/id/pull-request
        API->>GH: new branch, commit files, open DRAFT PR (never merge)
        API->>DB: audit: pull_request created
    end
```

## 4. Patch lifecycle

A patch is never written until it is approved with the SHA-256 of the exact diff that was reviewed. Any change to the diff or to the base files makes it `stale`.

```mermaid
stateDiagram-v2
    [*] --> validated: submit_patch passes validation
    [*] --> invalid: attempts exhausted
    validated --> approved: approve (hash must match)
    validated --> rejected: reject
    validated --> stale: workspace changed
    approved --> applied: apply (re-validated)
    approved --> stale: workspace changed
    applied --> [*]
    rejected --> [*]
    invalid --> [*]
    stale --> [*]

    note right of validated
        Download .patch allowed in
        validated, approved, applied
    end note
    note right of invalid
        Cannot be approved, applied
        or downloaded
    end note
```

## 5. Sandbox trust boundary

```mermaid
flowchart LR
    subgraph host["Host: trusted"]
        runner["sandbox/runner.py<br/>builds argv, no shell"]
        policy["policy.py<br/>only python -m pytest<br/>allowlisted flags and targets"]
        copy["Scratch copy<br/>no .env*, symlinks or ignored dirs<br/>plus patch overrides"]
        parse["parsers.py<br/>JUnit and exit code must agree,<br/>else ambiguous"]
    end

    subgraph container["Container: untrusted repository and patch code"]
        entry["Fixed entry script"]
        pytest["pytest"]
        limits["Non-root user, all capabilities dropped,<br/>no-new-privileges, read-only root,<br/>64 MB noexec tmpfs, no network,<br/>512 MB memory, 1 CPU, 128 pids,<br/>120 s wall clock"]
    end

    policy --> runner
    copy -->|read-only bind mount| container
    runner -->|docker run| container
    entry --> pytest
    container -->|stdout: JUnit only, size-capped| parse
    container -->|stderr: output, size-capped| runner
    parse --> result["Result: passed, failed, error, no_tests,<br/>timeout, ambiguous, or not run"]

    note1["No host credentials, Docker socket or<br/>unrelated directories are mounted.<br/>Docker shares the host kernel."]
    container --- note1
```

## 6. Data model (SQLite)

```mermaid
erDiagram
    runs ||--o{ run_events : "has"
    runs ||--o{ patches : "proposes"
    patches ||--o{ patch_audit : "records"
    patches ||--o{ patch_test_runs : "tested by"
    patches ||--o{ pull_requests : "sent as"

    runs {
        text id PK
        text workspace_id
        text mode "investigate or fix"
        text status "queued running completed failed cancelled"
    }
    run_events {
        int id PK
        text run_id FK
        text type
        text data_json "summaries only, no file contents"
    }
    patches {
        text id PK
        text run_id FK
        text status "validated invalid approved rejected applied stale"
        text diff_sha256
        text base_fingerprint
    }
    patch_audit {
        int id PK
        text patch_id FK
        text action "approval, rejection, apply, download, pull_request"
        text result "approved, rejected, applied, downloaded, created, failed, refused"
        text actor "local-user until authentication exists"
    }
    pull_requests {
        int id PK
        text patch_id FK
        text owner
        text repo
        text branch "ai-swe/patch-id-hash"
        int number
        bool draft "always true"
        text actor
    }
    patch_test_runs {
        int id PK
        text patch_id FK
        text phase "before or after"
        text outcome "passed failed error no_tests timeout ambiguous, or none if not run"
        text diff_sha256
    }
```

Column lists are abbreviated to the fields that explain the relationships; see `backend/app/db/database.py` for the full schema.
