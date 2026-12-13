from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app.config import get_settings
from app.core.auth import (
    SESSION_COOKIE,
    auth_enabled,
    credentials_from_scope,
    identify_key,
    resolve_identity,
    sessions,
)
from app.core.metrics import metrics
from app.core.rate_limit import rate_limiter

router = APIRouter(prefix="/auth", tags=["Auth"])

LOGIN_ATTEMPTS_PER_MINUTE = 10


class LoginRequest(BaseModel):
    key: str = Field(min_length=1, max_length=256)


class SessionInfo(BaseModel):
    auth_required: bool
    authenticated: bool
    user: str | None = None


@router.get("/session", response_model=SessionInfo)
def session_info(request: Request) -> SessionInfo:
    """Whether the API needs a login, and who the caller is. Public so the UI can decide."""
    required = auth_enabled()
    actor, _ = resolve_identity(request.scope)
    return SessionInfo(
        auth_required=required, authenticated=bool(actor) or not required, user=actor
    )


@router.post("/login", response_model=SessionInfo)
def login(body: LoginRequest, request: Request, response: Response) -> SessionInfo:
    if not auth_enabled():
        return SessionInfo(auth_required=False, authenticated=True)
    client = request.client.host if request.client else "unknown"
    if rate_limiter.hit(client, "login", LOGIN_ATTEMPTS_PER_MINUTE) is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many login attempts. Wait a minute."
        )
    name = identify_key(body.key)
    if name is None:
        metrics.inc("ai_swe_auth_failures_total", kind="bad_login")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid key.")
    response.set_cookie(
        SESSION_COOKIE,
        sessions.create(name),
        max_age=get_settings().auth_session_hours * 3600,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return SessionInfo(auth_required=True, authenticated=True, user=name)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response) -> None:
    _, token = credentials_from_scope(request.scope)
    if token:
        sessions.delete(token)
    response.delete_cookie(SESSION_COOKIE, path="/")
