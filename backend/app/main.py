import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi_swagger_ui_theme import setup_swagger_ui_theme

from app.api.routes.health import router as health_router
from app.api.routes.runs import router as runs_router
from app.api.routes.workspaces import router as workspaces_router
from app.config import get_settings
from app.db.database import fail_interrupted_runs
from app.services.run_service import run_manager
from app.services.workspace_service import cleanup_expired_workspaces

logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    deleted = cleanup_expired_workspaces()
    if deleted:
        logger.info("Removed %d expired workspace(s) on startup.", len(deleted))
    interrupted = fail_interrupted_runs()
    if interrupted:
        logger.info("Marked %d interrupted run(s) as failed on startup.", interrupted)
    try:
        yield
    finally:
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

app.include_router(health_router)
app.include_router(workspaces_router, prefix=settings.api_v1_prefix)
app.include_router(runs_router, prefix=settings.api_v1_prefix)

UI_FILE = Path(__file__).resolve().parent / "static" / "index.html"


@app.get("/ui", include_in_schema=False)
async def ui() -> FileResponse:
    return FileResponse(UI_FILE, media_type="text/html")


@app.get("/")
async def root() -> dict[str, str]:
    return {
        "message": "AI Software Engineer API",
        "docs": "/docs",
        "health": "/health",
        "ui": "/ui",
    }
