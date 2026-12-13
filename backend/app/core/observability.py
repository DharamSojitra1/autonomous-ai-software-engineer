"""Structured logging and request correlation (stdlib only).

- ``configure_logging`` installs one handler on the root logger, JSON lines by default.
- ``RequestLogMiddleware`` gives every HTTP request an id (returned as ``X-Request-ID``),
  and logs one summary line per request: method, path, status, duration, client.
  Query strings, headers and bodies are never logged, because they can hold uploaded
  code, task text or secrets.
- Every log message and exception text passes through ``redact_secrets`` before output.
"""

import contextvars
import json
import logging
import re
import time
import uuid
from datetime import UTC, datetime

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings
from app.core.metrics import metrics
from app.core.redaction import redact_secrets

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)

_HANDLER_MARK = "_ai_swe_handler"
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_QUIET_PATHS = frozenset({"/health"})
_EXTRA_FIELDS = ("method", "path", "status", "duration_ms", "client")

logger = logging.getLogger("app.request")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message, _ = redact_secrets(record.getMessage())
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        request_id = request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        for field in _EXTRA_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info:
            payload["exception"], _ = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message, _ = redact_secrets(record.getMessage())
        request_id = request_id_var.get()
        line = (
            f"{self.formatTime(record, '%H:%M:%S')} {record.levelname:<7} {record.name}: {message}"
        )
        if request_id:
            line += f" [req {request_id[:8]}]"
        if record.exc_info:
            trace, _ = redact_secrets(self.formatException(record.exc_info))
            line += "\n" + trace
        return line


def configure_logging() -> None:
    """Install (or replace) this app's root handler. Safe to call more than once."""
    settings = get_settings()
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_MARK, False):
            root.removeHandler(handler)
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter() if settings.log_format == "json" else TextFormatter())
    setattr(handler, _HANDLER_MARK, True)
    root.addHandler(handler)
    root.setLevel(settings.log_level.upper())


class RequestLogMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        supplied = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        request_id = supplied if _SAFE_REQUEST_ID.match(supplied) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message = {
                    **message,
                    "headers": [
                        *message.get("headers", []),
                        (b"x-request-id", request_id.encode()),
                    ],
                }
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            self._record(scope, 500, started)
            logger.exception("Unhandled error", extra=self._fields(scope, 500, started))
            raise
        else:
            self._record(scope, status, started)
            level = logging.DEBUG if scope["path"] in _QUIET_PATHS else logging.INFO
            logger.log(level, "request", extra=self._fields(scope, status, started))
        finally:
            request_id_var.reset(token)

    @staticmethod
    def _record(scope: Scope, status: int, started: float) -> None:
        # The router stores the matched route on the shared scope; unmatched paths share one label
        # so arbitrary URLs cannot create unbounded metric series.
        route = getattr(scope.get("route"), "path", None) or "unmatched"
        metrics.observe_request(scope["method"], route, status, time.perf_counter() - started)

    @staticmethod
    def _fields(scope: Scope, status: int, started: float) -> dict[str, object]:
        return {
            "method": scope["method"],
            "path": scope["path"],
            "status": status,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            "client": (scope.get("client") or ("unknown", 0))[0],
        }
