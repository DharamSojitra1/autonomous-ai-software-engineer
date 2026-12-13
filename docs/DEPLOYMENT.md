# Deployment

Scope (DEC-019): local or single-user self-hosting. The API has **no authentication**; anyone who can reach it can start runs, approve and apply patches. Do not expose it to the internet.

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

## Configuration

All settings come from environment variables (or `backend/.env`); names are the upper-case form of the fields in `backend/app/config.py`. Operational ones:

| Variable | Default | Meaning |
| --- | --- | --- |
| `LOG_FORMAT` | `json` | `json` (one object per line) or `text` |
| `LOG_LEVEL` | `INFO` | Standard level name |
| `RATE_LIMIT_PER_MINUTE` | `300` | Per client address, all `/api` requests (0 disables) |
| `RATE_LIMIT_WRITE_PER_MINUTE` | `30` | Per client address, POST/PUT/PATCH/DELETE (0 disables) |
| `WORKSPACE_TTL_HOURS` | `24` | Uploaded workspaces expire after this long |
| `WORKSPACE_ROOT`, `DATABASE_PATH` | `/app/data/...` in the image | Where state is stored |

## Logging

Each request produces one line with `request_id`, method, path, status, duration and client address. Query strings, headers and bodies are never logged. Messages and exception text pass through the secret redactor. Clients may send `X-Request-ID` (8–64 characters of `A-Z a-z 0-9 . _ -`); otherwise one is generated. It is returned in the `X-Request-ID` response header. `/health` is logged at debug level only.

## Rate limiting

Per-process, in-memory, fixed one-minute windows, keyed by the socket peer address. Forwarded headers are not trusted, so behind a reverse proxy all users share one bucket: enforce limits at the proxy in that case. A limited request gets `429` with `Retry-After`. Limits reset when the server restarts.

## Still missing for a public deployment

Authentication and per-user identity, TLS, a shared rate-limit store for multiple processes, PostgreSQL instead of SQLite for multiple processes, log shipping and metrics, and a hardened way to run the sandbox (gVisor or a microVM) for untrusted repositories.
