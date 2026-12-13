"""Optional API-key authentication (off unless AUTH_API_KEYS is set).

Configuration: ``AUTH_API_KEYS="alice:<key>,bob:<key>"`` — each key is at least 16 characters.
Invalid configuration stops the server at startup rather than running unauthenticated.

Two ways to authenticate, both resolving to the key's name, which becomes the actor in the
patch audit trail:
- API clients: ``Authorization: Bearer <key>``.
- The browser UI: ``POST /api/v1/auth/login`` exchanges a key for a random session token in an
  HttpOnly, SameSite=Strict cookie (so EventSource streams work without exposing the key to
  scripts). Sessions live in memory and expire; a restart logs everyone out.

Everything under the API prefix requires authentication except the auth endpoints themselves.
``/health``, ``/``, ``/docs`` and the static UI stay public (they expose no repository data).
"""

import hmac
import re
import secrets
import threading
import time
from http.cookies import CookieError, SimpleCookie

from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import get_settings
from app.core.metrics import metrics

SESSION_COOKIE = "ai_swe_session"
MIN_KEY_LENGTH = 16
MAX_SESSIONS = 1_000
_NAME = re.compile(r"^[A-Za-z0-9._-]{1,40}$")


class AuthConfigError(ValueError):
    """AUTH_API_KEYS is set but invalid."""


def configured_keys() -> dict[str, str]:
    """Return {name: key}; empty when authentication is disabled."""
    secret = get_settings().auth_api_keys
    raw = secret.get_secret_value().strip() if secret else ""
    if not raw:
        return {}
    keys: dict[str, str] = {}
    for entry in raw.split(","):
        name, separator, key = entry.strip().partition(":")
        if not separator or not _NAME.match(name):
            raise AuthConfigError(
                "AUTH_API_KEYS entries must look like name:key (name: A-Z a-z 0-9 . _ -)."
            )
        if len(key) < MIN_KEY_LENGTH:
            raise AuthConfigError(
                f"The key for '{name}' is shorter than {MIN_KEY_LENGTH} characters."
            )
        if name in keys:
            raise AuthConfigError(f"Duplicate name '{name}' in AUTH_API_KEYS.")
        keys[name] = key
    return keys


def auth_enabled() -> bool:
    return bool(configured_keys())


def identify_key(candidate: str) -> str | None:
    """Return the name for a valid key. Compares against every key in constant time."""
    found: str | None = None
    for name, key in configured_keys().items():
        if hmac.compare_digest(candidate.encode(), key.encode()):
            found = name
    return found


class SessionStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, tuple[str, float]] = {}

    def create(self, name: str) -> str:
        token = secrets.token_urlsafe(32)
        expires = time.monotonic() + get_settings().auth_session_hours * 3600
        with self._lock:
            if len(self._sessions) >= MAX_SESSIONS:
                now = time.monotonic()
                self._sessions = {t: v for t, v in self._sessions.items() if v[1] > now}
                if len(self._sessions) >= MAX_SESSIONS:
                    oldest = min(self._sessions, key=lambda t: self._sessions[t][1])
                    del self._sessions[oldest]
            self._sessions[token] = (name, expires)
        return token

    def get(self, token: str) -> str | None:
        with self._lock:
            entry = self._sessions.get(token)
            if entry is None:
                return None
            if entry[1] <= time.monotonic():
                del self._sessions[token]
                return None
            # A key removed from the configuration invalidates its sessions.
            return entry[0] if entry[0] in configured_keys() else None

    def delete(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(token, None)

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()


sessions = SessionStore()


def credentials_from_scope(scope: Scope) -> tuple[str | None, str | None]:
    """Return (bearer_key, session_token) found in the request headers."""
    bearer = token = None
    for header, value in scope["headers"]:
        if header == b"authorization":
            scheme, _, rest = value.decode("latin-1").partition(" ")
            if scheme.lower() == "bearer" and rest.strip():
                bearer = rest.strip()
        elif header == b"cookie":
            cookie: SimpleCookie = SimpleCookie()
            try:
                cookie.load(value.decode("latin-1"))
            except CookieError:
                cookie = SimpleCookie()  # a malformed cookie header carries no session
            if SESSION_COOKIE in cookie:
                token = cookie[SESSION_COOKIE].value
    return bearer, token


def resolve_identity(scope: Scope) -> tuple[str | None, str | None]:
    """Return (actor name, session token used) for the request, if any."""
    bearer, token = credentials_from_scope(scope)
    if bearer:
        name = identify_key(bearer)
        if name:
            return name, None
    if token:
        name = sessions.get(token)
        if name:
            return name, token
    return None, None


class AuthMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        settings = get_settings()
        path: str = scope["path"]
        prefix = settings.api_v1_prefix
        if not path.startswith(prefix) or not auth_enabled():
            await self.app(scope, receive, send)
            return

        actor, _ = resolve_identity(scope)
        if actor:
            scope.setdefault("state", {})["actor"] = actor
        if actor or path.startswith(f"{prefix}/auth/"):
            await self.app(scope, receive, send)
            return

        metrics.inc("ai_swe_auth_failures_total", kind="unauthenticated")
        body = b'{"detail":"Authentication required."}'
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"www-authenticate", b"Bearer"),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
