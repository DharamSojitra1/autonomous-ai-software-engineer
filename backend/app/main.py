import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi_swagger_ui_theme import setup_swagger_ui_theme

from app.api.routes.auth import router as auth_router
from app.api.routes.github import router as github_router
from app.api.routes.health import router as health_router
from app.api.routes.metrics import router as metrics_router
from app.api.routes.patches import router as patches_router
from app.api.routes.runs import router as runs_router
from app.api.routes.workspaces import router as workspaces_router
from app.config import get_settings
from app.core.auth import AuthMiddleware, configured_keys
from app.core.observability import RequestLogMiddleware, configure_logging
from app.core.rate_limit import RateLimitMiddleware
from app.db.database import fail_interrupted_runs
from app.services.run_service import run_manager
from app.services.workspace_service import cleanup_expired_workspaces

logger = logging.getLogger(__name__)
settings = get_settings()
configure_logging()


async def _periodic_cleanup(interval_seconds: float) -> None:
    """Remove expired workspaces while the server runs, skipping any with an active run."""
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            deleted = await asyncio.to_thread(
                cleanup_expired_workspaces, is_busy=run_manager.has_active_run
            )
            if deleted:
                logger.info("Removed %d expired workspace(s).", len(deleted))
        except Exception:
            logger.exception("Periodic workspace cleanup failed.")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    configured_keys()  # fail closed: invalid AUTH_API_KEYS stops startup instead of disabling auth
    # No run can be active yet: interrupted runs are failed just below.
    deleted = cleanup_expired_workspaces()
    if deleted:
        logger.info("Removed %d expired workspace(s) on startup.", len(deleted))
    interrupted = fail_interrupted_runs()
    if interrupted:
        logger.info("Marked %d interrupted run(s) as failed on startup.", interrupted)
    interval = settings.workspace_cleanup_interval_minutes * 60
    cleaner = asyncio.create_task(_periodic_cleanup(interval)) if interval > 0 else None
    try:
        yield
    finally:
        if cleaner is not None:
            cleaner.cancel()
        run_manager.shutdown()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "An AI software engineering agent that investigates bugs, "
        "proposes code patches, and runs tests safely."
    ),
    docs_url=None,
    lifespan=lifespan,
)
setup_swagger_ui_theme(app)

# Added last = outermost: request ids and logging also cover rate-limited (429) and
# unauthenticated (401) responses, and unauthenticated floods are rate limited.
app.add_middleware(AuthMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(RequestLogMiddleware)

app.include_router(health_router)
app.include_router(auth_router, prefix=settings.api_v1_prefix)
app.include_router(workspaces_router, prefix=settings.api_v1_prefix)
app.include_router(runs_router, prefix=settings.api_v1_prefix)
app.include_router(patches_router, prefix=settings.api_v1_prefix)
app.include_router(github_router, prefix=settings.api_v1_prefix)
app.include_router(metrics_router, prefix=settings.api_v1_prefix)

# The React app (frontend/) is built into frontend/dist and served at /ui.
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

if (FRONTEND_DIST / "index.html").is_file():
    app.mount("/ui", StaticFiles(directory=FRONTEND_DIST, html=True), name="ui")
else:

    @app.get("/ui", include_in_schema=False)
    async def ui_not_built() -> HTMLResponse:
        return HTMLResponse(
            "<!DOCTYPE html><title>UI not built</title><p>The web UI has not been built. "
            "Run <code>npm install</code> and <code>npm run build</code> in <code>frontend/</code>, "
            "or use <code>npm run dev</code> during development.</p>",
            status_code=503,
        )


@app.get("/")
async def root() -> dict[str, str]:
    return {
        "message": "AI Software Engineer API",
        "docs": "/docs",
        "health": "/health",
        "ui": "/ui",
    }
