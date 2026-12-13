from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import get_settings
from app.core.metrics import Metrics, metrics
from app.db import database
from app.main import app

API = get_settings().api_v1_prefix
client = TestClient(app)


def scrape(c: TestClient = client, **kwargs) -> str:
    response = c.get(f"{API}/metrics", **kwargs)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    return response.text


def test_render_counters_and_escaping():
    m = Metrics()
    m.describe("x_total", "An example.")
    m.inc("x_total", route='/a"b\\c', kind="k")
    m.inc("x_total", 2, route='/a"b\\c', kind="k")

    text = m.render()

    assert "# TYPE x_total counter" in text
    assert 'x_total{kind="k",route="/a\\"b\\\\c"} 3' in text


def test_histogram_buckets_are_cumulative():
    m = Metrics()
    m.observe_request("GET", "/r", 200, 0.02)
    m.observe_request("GET", "/r", 200, 3.0)

    text = m.render()

    assert 'ai_swe_http_request_duration_seconds_bucket{route="/r",le="0.05"} 1' in text
    assert 'ai_swe_http_request_duration_seconds_bucket{route="/r",le="5"} 2' in text
    assert 'ai_swe_http_request_duration_seconds_bucket{route="/r",le="+Inf"} 2' in text
    assert 'ai_swe_http_request_duration_seconds_count{route="/r"} 2' in text
    assert 'ai_swe_http_request_duration_seconds_sum{route="/r"} 3.02' in text


def test_requests_are_counted_by_route_template_not_concrete_path():
    metrics.reset()

    client.get(f"{API}/workspaces/00000000-0000-0000-0000-000000000001")
    client.get(f"{API}/workspaces/00000000-0000-0000-0000-000000000002")
    client.get("/no/such/page/123")
    text = scrape()

    assert 'route="/workspaces/{workspace_id}"' in text
    assert "00000000-0000-0000" not in text  # no per-id series
    assert (
        'ai_swe_http_requests_total{method="GET",route="/workspaces/{workspace_id}",status="404"} 2'
        in text
    )
    assert 'route="unmatched"' in text and "/no/such/page" not in text


def test_run_and_patch_gauges_come_from_the_database():
    with database.connect() as conn:
        conn.execute(
            "INSERT INTO runs (id, workspace_id, task, mode, status, created_at, updated_at)"
            " VALUES ('r1', 'w', 't', 'fix', 'completed', 'now', 'now')"
        )
        conn.execute(
            "INSERT INTO patches (id, run_id, workspace_id, status, summary, edits_json, validation_json,"
            " diff, diff_sha256, base_fingerprint, created_at, updated_at)"
            " VALUES ('p1', 'r1', 'w', 'validated', 's', '[]', '{}', '', '', '', 'now', 'now')"
        )

    text = scrape()

    assert 'ai_swe_runs{mode="fix",status="completed"} 1' in text
    assert 'ai_swe_patches{status="validated"} 1' in text


def test_rate_limit_and_auth_failures_are_counted(monkeypatch):
    metrics.reset()
    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 1)
    client.get(f"{API}/workspaces/x")
    client.get(f"{API}/workspaces/x")  # limited
    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 0)
    monkeypatch.setattr(get_settings(), "auth_api_keys", SecretStr("alice:" + "a" * 24))
    client.get(f"{API}/workspaces/x")  # 401
    client.post(f"{API}/auth/login", json={"key": "wrong-key-wrong-key"})
    text = scrape(headers={"Authorization": "Bearer " + "a" * 24})

    assert "ai_swe_rate_limited_total 1" in text
    assert 'ai_swe_auth_failures_total{kind="unauthenticated"} 1' in text
    assert 'ai_swe_auth_failures_total{kind="bad_login"} 1' in text


def test_metrics_endpoint_requires_auth_when_enabled(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_api_keys", SecretStr("alice:" + "a" * 24))

    assert client.get(f"{API}/metrics").status_code == 401
    assert (
        client.get(f"{API}/metrics", headers={"Authorization": "Bearer " + "a" * 24}).status_code
        == 200
    )
