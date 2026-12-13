"""In-memory, per-client rate limiting for the API (pure ASGI, so SSE streams are not buffered).

Fixed windows of one minute, keyed by client address and by limit kind:
- every ``/api`` request counts toward ``rate_limit_per_minute``;
- state-changing requests (POST/PUT/PATCH/DELETE) also count toward the stricter
  ``rate_limit_write_per_minute``, because they start LLM runs, upload archives or
  start sandbox containers.

A limit of 0 disables that check. The client address is the socket peer; forwarded
headers are never trusted, so behind a reverse proxy every client shares the proxy's
bucket (put the limit at the proxy instead). State is per process and lost on restart.
"""

import json
import threading
import time
from collections.abc import Callable

from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import get_settings
from app.core.metrics import metrics

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
WINDOW_SECONDS = 60
MAX_TRACKED_KEYS = 10_000


class RateLimiter:
    """Fixed-window counter with a bounded number of tracked keys."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, str], tuple[int, int]] = {}

    def hit(self, client: str, kind: str, limit: int) -> int | None:
        """Count one request. Return None if allowed, else seconds until the window resets."""
        if limit <= 0:
            return None
        now = self._clock()
        window = int(now // WINDOW_SECONDS)
        with self._lock:
            if len(self._counters) >= MAX_TRACKED_KEYS:
                self._counters = {k: v for k, v in self._counters.items() if v[0] == window}
                if len(self._counters) >= MAX_TRACKED_KEYS:
                    self._counters.clear()  # under attack: forget rather than grow
            stored_window, count = self._counters.get((client, kind), (window, 0))
            if stored_window != window:
                count = 0
            count += 1
            self._counters[(client, kind)] = (window, count)
        if count > limit:
            return max(1, int((window + 1) * WINDOW_SECONDS - now) + 1)
        return None

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()


rate_limiter = RateLimiter()


class RateLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        settings = get_settings()
        if not scope["path"].startswith(settings.api_v1_prefix):
            await self.app(scope, receive, send)
            return

        client = (scope.get("client") or ("unknown", 0))[0]
        retry_after = rate_limiter.hit(client, "all", settings.rate_limit_per_minute)
        if retry_after is None and scope["method"] in WRITE_METHODS:
            retry_after = rate_limiter.hit(client, "write", settings.rate_limit_write_per_minute)
        if retry_after is None:
            await self.app(scope, receive, send)
            return

        metrics.inc("ai_swe_rate_limited_total")
        body = json.dumps({"detail": "Too many requests. Slow down and retry shortly."}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"retry-after", str(retry_after).encode()),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
