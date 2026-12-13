from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from app.core.metrics import Labels, metrics
from app.db import database

router = APIRouter(tags=["Operations"])


def _gauges() -> dict[str, tuple[str, dict[Labels, float]]]:
    runs: dict[Labels, float] = {}
    for mode, status, count in database.count_runs():
        runs[(("mode", mode), ("status", status))] = float(count)
    patches: dict[Labels, float] = {}
    for status, count in database.count_patches():
        patches[(("status", status),)] = float(count)
    return {
        "ai_swe_runs": ("Stored runs by mode and status.", runs),
        "ai_swe_patches": ("Stored patches by status.", patches),
    }


@router.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics() -> PlainTextResponse:
    """Prometheus text metrics. Under the API prefix, so authentication and rate limits apply."""
    return PlainTextResponse(
        metrics.render(_gauges()),
        media_type="text/plain; version=0.0.4; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )
