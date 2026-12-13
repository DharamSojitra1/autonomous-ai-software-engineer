import json
import logging

from fastapi.testclient import TestClient

from app.config import get_settings
from app.core.observability import JsonFormatter, TextFormatter, request_id_var
from app.core.rate_limit import MAX_TRACKED_KEYS, WINDOW_SECONDS, RateLimiter
from app.main import app

client = TestClient(app)
API = get_settings().api_v1_prefix


# --- Rate limiting ---------------------------------------------------------------


def test_limiter_blocks_after_limit_and_reports_retry_after():
    now = [1000.0]
    limiter = RateLimiter(clock=lambda: now[0])

    assert [limiter.hit("a", "all", 2) for _ in range(2)] == [None, None]
    retry = limiter.hit("a", "all", 2)

    assert retry is not None and 1 <= retry <= WINDOW_SECONDS + 1


def test_limiter_resets_in_next_window_and_separates_clients():
    now = [1000.0]
    limiter = RateLimiter(clock=lambda: now[0])
    limiter.hit("a", "all", 1)
    assert limiter.hit("a", "all", 1) is not None
    assert limiter.hit("b", "all", 1) is None  # another client is unaffected

    now[0] += WINDOW_SECONDS
    assert limiter.hit("a", "all", 1) is None


def test_limiter_zero_disables_and_memory_is_bounded():
    limiter = RateLimiter(clock=lambda: 5.0)
    assert all(limiter.hit("a", "all", 0) is None for _ in range(50))

    for i in range(MAX_TRACKED_KEYS + 10):
        limiter.hit(f"client-{i}", "all", 5)
    assert len(limiter._counters) <= MAX_TRACKED_KEYS


def test_api_returns_429_with_retry_after(monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 3)
    url = f"{API}/workspaces/00000000-0000-0000-0000-000000000000"

    statuses = [client.get(url).status_code for _ in range(5)]

    assert statuses[:3] == [404, 404, 404]
    assert statuses[3:] == [429, 429]
    limited = client.get(url)
    assert limited.json() == {"detail": "Too many requests. Slow down and retry shortly."}
    assert int(limited.headers["retry-after"]) >= 1
    assert limited.headers["cache-control"] == "no-store"
    assert limited.headers["x-request-id"]  # rate-limited responses are still correlated


def test_write_requests_have_a_stricter_limit(monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_write_per_minute", 2)
    url = f"{API}/workspaces/00000000-0000-0000-0000-000000000000"

    deletes = [client.delete(url).status_code for _ in range(3)]
    reads = client.get(url).status_code

    assert deletes == [404, 404, 429]
    assert reads == 404  # reads are not subject to the write limit


def test_health_and_ui_are_not_rate_limited(monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 1)
    monkeypatch.setattr(get_settings(), "rate_limit_write_per_minute", 1)

    assert all(client.get("/health").status_code == 200 for _ in range(5))


# --- Logging ---------------------------------------------------------------------


def make_record(message: str, **extra) -> logging.LogRecord:
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, message, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_json_formatter_outputs_one_valid_object_with_request_id():
    token = request_id_var.set("req-12345678")
    try:
        line = JsonFormatter().format(make_record("hello", method="GET", status=200))
    finally:
        request_id_var.reset(token)

    data = json.loads(line)
    assert "\n" not in line
    assert data["message"] == "hello" and data["level"] == "INFO"
    assert data["request_id"] == "req-12345678"
    assert data["method"] == "GET" and data["status"] == 200


def test_formatters_redact_secrets():
    secret = "sk_live_" + "a1b2c3d4e5f6g7h8i9j0k1l2"
    record = make_record(f'config api_key = "{secret}" loaded')

    assert secret not in JsonFormatter().format(record)
    assert secret not in TextFormatter().format(record)


def test_formatter_redacts_exception_text():
    secret = "sk_live_" + "a1b2c3d4e5f6g7h8i9j0k1l2"
    try:
        raise RuntimeError(f'bad api_key = "{secret}"')
    except RuntimeError:
        import sys

        record = logging.LogRecord(
            "app.test", logging.ERROR, __file__, 1, "failed", None, sys.exc_info()
        )

    assert secret not in JsonFormatter().format(record)


def test_request_gets_id_and_is_logged_without_query_string(caplog):
    caplog.set_level(logging.INFO, logger="app.request")

    response = client.get("/", params={"token": "super-secret-value"})

    request_id = response.headers["x-request-id"]
    assert len(request_id) == 32
    record = next(r for r in caplog.records if r.name == "app.request" and r.path == "/")
    assert (record.method, record.status) == ("GET", 200)
    assert record.duration_ms >= 0
    # (The test client's own httpx logger prints the URL; only this app's records matter.)
    app_lines = [JsonFormatter().format(r) for r in caplog.records if r.name == "app.request"]
    assert app_lines and all("super-secret-value" not in line for line in app_lines)


def test_safe_incoming_request_id_is_kept_and_unsafe_one_replaced():
    good = client.get("/", headers={"X-Request-ID": "trace-abc-12345"})
    bad = client.get("/", headers={"X-Request-ID": "bad id\twith spaces"})

    assert good.headers["x-request-id"] == "trace-abc-12345"
    assert bad.headers["x-request-id"] != "bad id\twith spaces"
    assert len(bad.headers["x-request-id"]) == 32


def test_health_checks_are_logged_quietly(caplog):
    caplog.set_level(logging.INFO, logger="app.request")

    client.get("/health")

    assert not [r for r in caplog.records if r.name == "app.request"]
