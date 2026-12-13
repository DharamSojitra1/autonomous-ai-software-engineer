# Deployment

Scope (DEC-019): local or small-team self-hosting. Authentication is **off by default**: with it off, anyone who can reach the API can start runs, approve and apply patches. Turn it on (below) before letting anyone else reach the server, and still do not expose it directly to the internet: there is no TLS, and rate limits and sessions are per process.

## Run the application image

```powershell
docker build -t ai-swe-app:local .
docker run -d --name ai-swe-app -p 127.0.0.1:8000:8000 `
  -e GROQ_API_KEY=<your key> `
  -v ai-swe-data:/app/data `
  ai-swe-app:local
```

Open http://127.0.0.1:8000/ui. Bind the port to `127.0.0.1` as shown; omitting that exposes the unauthenticated API on every network interface.

- The image runs as a non-root user (uid 10001) and stores the database and workspaces in the `/app/data` volume.
- Passing the key with `-e` puts it in the container's inspect data. For anything beyond a local demo, use an env file (`--env-file`, git-ignored) or a secrets mechanism.
- Health check: `GET /health` (also used by the image's `HEALTHCHECK`).

## Tests inside the container are not run

The application container has no Docker CLI and is **not** given the Docker socket (mounting it would be root-equivalent access to the host). Sandbox test runs therefore report "not run" with the reason. To get real before/after test results, run the backend on a host that has Docker and the sandbox image:

```powershell
docker build -f docker/sandbox.Dockerfile -t ai-swe-sandbox:py3.12 docker
```

then start the backend as described in the README. Running the sandbox from inside a container (for example Docker-in-Docker or a rootless socket proxy) is not designed or verified yet.

## Authentication (optional)

Set `AUTH_API_KEYS` to one or more `name:key` pairs; each key must be at least 16 characters:

```powershell
$env:AUTH_API_KEYS = "alice:<long random key>,bob:<another long random key>"
```

- With it set, every `/api/v1` endpoint (including `/metrics`, the SSE stream and the `.patch` download) needs credentials. `/health`, the UI shell and `/docs` stay public because they expose no repository data.
- **API clients** send `Authorization: Bearer <key>`.
- **The web UI** shows a sign-in form, exchanges the key for a random session token in an HttpOnly, SameSite=Strict cookie (the key is never kept in the browser), and has a Sign out button. Sessions last `AUTH_SESSION_HOURS` (12) and live in memory, so a restart signs everyone out. Removing a key from the configuration ends its sessions.
- The key's name is recorded as the actor in the patch audit trail (approve, reject, apply, download) instead of `local-user`.
- Invalid `AUTH_API_KEYS` (short key, duplicate or malformed entry) stops the server at startup; it never falls back to running open.
- Login attempts are limited to 10 per minute per client address. Serve it over HTTPS (for example behind a reverse proxy) so keys and cookies are not sent in clear text; the cookie is marked `Secure` automatically when the request arrives over HTTPS.
- Everyone with a key can see and act on every run and workspace: there are no per-user permissions or tenant separation.

## Metrics

`GET /api/v1/metrics` returns Prometheus text. It is under the API prefix, so authentication (use the Bearer header) and rate limits apply. Series: `ai_swe_http_requests_total` and `ai_swe_http_request_duration_seconds` (by method, route template and status; concrete paths and ids are never labels), `ai_swe_rate_limited_total`, `ai_swe_auth_failures_total`, `ai_swe_sandbox_runs_total` (by phase and outcome, including `not_run`), and `ai_swe_runs` / `ai_swe_patches` gauges read from the database when scraped. Counters live in memory and reset on restart. There is no tracing.

## Configuration

All settings come from environment variables (or `backend/.env`); names are the upper-case form of the fields in `backend/app/config.py`. Operational ones:

| Variable | Default | Meaning |
| --- | --- | --- |
| `LOG_FORMAT` | `json` | `json` (one object per line) or `text` |
| `LOG_LEVEL` | `INFO` | Standard level name |
| `RATE_LIMIT_PER_MINUTE` | `300` | Per client address, all `/api` requests (0 disables) |
| `RATE_LIMIT_WRITE_PER_MINUTE` | `30` | Per client address, POST/PUT/PATCH/DELETE (0 disables) |
| `AUTH_API_KEYS` | unset | `name:key,...` turns authentication on |
| `AUTH_SESSION_HOURS` | `12` | Browser session lifetime |
| `WORKSPACE_TTL_HOURS` | `24` | Uploaded workspaces expire after this long |
| `WORKSPACE_ROOT`, `DATABASE_PATH` | `/app/data/...` in the image | Where state is stored |

## Logging

Each request produces one line with `request_id`, method, path, status, duration and client address. Query strings, headers and bodies are never logged. Messages and exception text pass through the secret redactor. Clients may send `X-Request-ID` (8–64 characters of `A-Z a-z 0-9 . _ -`); otherwise one is generated. It is returned in the `X-Request-ID` response header. `/health` is logged at debug level only.

## Rate limiting

Per-process, in-memory, fixed one-minute windows, keyed by the socket peer address. Forwarded headers are not trusted, so behind a reverse proxy all users share one bucket: enforce limits at the proxy in that case. A limited request gets `429` with `Retry-After`. Limits reset when the server restarts.

## Still missing for a public deployment

TLS (use a reverse proxy), per-user permissions, a shared session and rate-limit store for multiple processes, PostgreSQL instead of SQLite for multiple processes, log shipping and tracing, and a hardened way to run the sandbox (gVisor or a microVM) for untrusted repositories.
