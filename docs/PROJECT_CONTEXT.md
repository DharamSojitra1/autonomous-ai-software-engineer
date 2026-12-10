# Project Context and Memory

This document is the concise handoff context for a new chat or AI assistant. Keep it current.

## Developer context

- The developer has experience with blockchain development and is transitioning toward GenAI and Agentic AI.
- The developer has already built a separate project called **AI Developer Assistant**.
- That existing project README documents FastAPI, LangChain, LangGraph, Groq, Gemini embeddings, ChromaDB, hybrid retrieval, reranking, agent routing, tool use, authentication, streaming, evaluation, testing, and deployment configuration.
- The new project should build on lessons learned, but should remain a separate repository/product with a distinct core capability.

## New project

- Working name: **Autonomous AI Software Engineer**.
- Name is provisional and can be changed later.
- Core difference: operate on real software repositories through controlled inspect → investigate → propose → approve → test → report workflows, rather than mainly answering developer questions.
- Intended portfolio emphasis: Agentic AI, code/repository understanding, tool orchestration, safe code changes, automated testing, evaluation, and production engineering.

## Current status

- Phase: Phases 1–3 implemented and tested (2026-12-10); next is the real-LLM baseline evaluation (investigate and fix mode), then Phase 4 (sandboxed test execution).
- A FastAPI backend baseline is present and includes health/root routes, workspace creation, ZIP upload, safe archive extraction, file listing, UTF-8 file reading, and literal code search.
- Tests exist for the implemented health, workspace, repository, upload, and security behavior. On 2026-12-09, 29 tests passed and 2 symlink tests were skipped on Windows (symlink creation not permitted); Ruff lint passes.
- The read-only investigation agent, SQLite run history, SSE streaming, a minimal /ui page and the evaluation dataset/harness exist and are tested with a scripted fake LLM. No real-LLM run has been measured (no GROQ_API_KEY was configured).
- Fix mode proposes validated patches; approved patches can be applied to the workspace copy through the React review UI. No sandboxed test runner, authentication, or GitHub integration exists.
- Product requirements and safety boundaries still need to be agreed before consequential automation is added.
- The user prefers to understand the project and its design before rushing into implementation.
- Cost matters: start with available free LLM API access where feasible, including a compatible Groq model, while respecting changing quotas and model capabilities.

## Reuse strategy

Potentially reusable concepts or modules from the previous project:
- FastAPI patterns and Pydantic schemas
- Groq LLM integration and retry handling
- LangGraph workflows
- Authentication patterns, if needed
- Streaming, logging, tests, and evaluation practices

Do not copy the entire previous project by default. Inspect source code, license, coupling, and actual requirements before reusing code. Reuse only what is useful and appropriate.

## Open questions

- Final product name and repository name
- Whether ZIP upload remains the only Phase 1 input method or is supplemented by an authorized repository reference later
- Initial supported language/framework (Python/FastAPI is a reasonable candidate, but not finalized)
- Sandbox technology and deployment constraints
- Exact model and fallback strategy based on current tool-calling support and free-tier limits
- Whether code RAG is needed for the MVP or can be deferred
- Hosting and persistent storage choices

## Current implementation notes

- Workspace storage defaults to data/workspaces and is configurable through settings.
- The implemented read-only repository service ignores common generated directories and selected environment files, rejects traversal and symlink access, limits file reads/searches, redacts likely secrets in returned text, supports line-range reads, and returns workspace-relative paths.
- Workspaces can be inspected (GET) and deleted (DELETE) through the API and expire after workspace_ttl_hours (default 24).
- ZIP validation rejects empty archives, unsafe paths, duplicate paths, symlinks, encrypted entries, excessive entry counts, and excessive expanded size.
- Resolved on 2026-12-09: fastapi-swagger-ui-theme and python-multipart are declared in the dependency manifests, the duplicate max_upload_size_mb setting was removed, and local data/ is git-ignored.

## Update policy

Update this file when the project goal, major constraints, current phase, or important decisions change. Keep implementation status factual.
