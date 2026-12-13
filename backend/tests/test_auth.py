import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import get_settings
from app.core.auth import (
    SESSION_COOKIE,
    AuthConfigError,
    configured_keys,
    identify_key,
    sessions,
)
from app.core.rate_limit import rate_limiter
from app.main import app

API = get_settings().api_v1_prefix
ALICE = "a" * 24
BOB = "b" * 24
PROTECTED = f"{API}/workspaces/00000000-0000-0000-0000-000000000000"


@pytest.fixture(autouse=True)
def clean_sessions():
    sessions.clear()
    yield
    sessions.clear()


def enable(monkeypatch, value: str = f"alice:{ALICE},bob:{BOB}") -> TestClient:
    monkeypatch.setattr(get_settings(), "auth_api_keys", SecretStr(value))
    return TestClient(app)


# --- Configuration ---------------------------------------------------------------


def test_disabled_by_default_and_api_is_open(monkeypatch):
    client = TestClient(app)

    assert configured_keys() == {}
    assert client.get(PROTECTED).status_code == 404  # reaches the route, not a 401
    info = client.get(f"{API}/auth/session").json()
    assert info == {"auth_required": False, "authenticated": True, "user": None}


@pytest.mark.parametrize(
    "bad",
    ["nocolon", "alice:short", f"bad name:{ALICE}", f"alice:{ALICE},alice:{BOB}", f":{ALICE}"],
)
def test_invalid_configuration_is_rejected(monkeypatch, bad):
    monkeypatch.setattr(get_settings(), "auth_api_keys", SecretStr(bad))

    with pytest.raises(AuthConfigError):
        configured_keys()


def test_invalid_configuration_stops_startup(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_api_keys", SecretStr("alice:short"))

    with pytest.raises(AuthConfigError), TestClient(app):
        pass


def test_identify_key(monkeypatch):
    enable(monkeypatch)

    assert identify_key(ALICE) == "alice"
    assert identify_key(BOB) == "bob"
    assert identify_key("c" * 24) is None
    assert identify_key("") is None


# --- Enforcement -----------------------------------------------------------------


def test_requests_without_credentials_get_401(monkeypatch):
    client = enable(monkeypatch)

    response = client.get(PROTECTED)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": "Authentication required."}
    assert response.headers["x-request-id"]  # still correlated in logs


def test_every_api_area_is_protected(monkeypatch):
    client = enable(monkeypatch)

    for method, path in [
        ("GET", f"{API}/runs/x"),
        ("POST", f"{API}/runs"),
        ("GET", f"{API}/runs/x/stream"),
        ("GET", f"{API}/patches/x/diff"),
        ("POST", f"{API}/patches/x/apply"),
        ("GET", f"{API}/patches/x/download"),
        ("POST", f"{API}/workspaces/upload"),
        ("DELETE", PROTECTED),
    ]:
        assert client.request(method, path).status_code == 401, (method, path)


def test_public_paths_stay_open(monkeypatch):
    client = enable(monkeypatch)

    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 200
    assert client.get(f"{API}/auth/session").json()["auth_required"] is True


def test_bearer_key_authenticates(monkeypatch):
    client = enable(monkeypatch)

    ok = client.get(PROTECTED, headers={"Authorization": f"Bearer {ALICE}"})
    wrong = client.get(PROTECTED, headers={"Authorization": f"Bearer {'c' * 24}"})
    basic = client.get(PROTECTED, headers={"Authorization": f"Basic {ALICE}"})

    assert ok.status_code == 404  # authenticated; the workspace just does not exist
    assert wrong.status_code == 401
    assert basic.status_code == 401


# --- Login sessions --------------------------------------------------------------


def test_login_sets_httponly_strict_cookie_and_grants_access(monkeypatch):
    client = enable(monkeypatch)

    response = client.post(f"{API}/auth/login", json={"key": ALICE})

    assert response.status_code == 200
    assert response.json() == {"auth_required": True, "authenticated": True, "user": "alice"}
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert ALICE not in cookie  # the cookie is a random token, never the key
    assert client.get(PROTECTED).status_code == 404
    assert client.get(f"{API}/auth/session").json()["user"] == "alice"


def test_wrong_key_is_rejected_without_cookie(monkeypatch):
    client = enable(monkeypatch)

    response = client.post(f"{API}/auth/login", json={"key": "c" * 24})

    assert response.status_code == 401
    assert "set-cookie" not in response.headers
    assert client.get(PROTECTED).status_code == 401


def test_logout_ends_the_session(monkeypatch):
    client = enable(monkeypatch)
    client.post(f"{API}/auth/login", json={"key": ALICE})
    assert client.get(PROTECTED).status_code == 404

    assert client.post(f"{API}/auth/logout").status_code == 204

    assert client.get(PROTECTED).status_code == 401


def test_unknown_session_token_is_rejected(monkeypatch):
    client = enable(monkeypatch)
    client.cookies.set(SESSION_COOKIE, "not-a-real-token")

    assert client.get(PROTECTED).status_code == 401


def test_session_dies_when_its_key_is_removed(monkeypatch):
    client = enable(monkeypatch)
    client.post(f"{API}/auth/login", json={"key": BOB})
    assert client.get(PROTECTED).status_code == 404

    monkeypatch.setattr(get_settings(), "auth_api_keys", SecretStr(f"alice:{ALICE}"))

    assert client.get(PROTECTED).status_code == 401


def test_expired_session_is_rejected(monkeypatch):
    client = enable(monkeypatch)
    monkeypatch.setattr(get_settings(), "auth_session_hours", 0)
    client.post(f"{API}/auth/login", json={"key": ALICE})

    assert client.get(PROTECTED).status_code == 401


def test_login_attempts_are_limited(monkeypatch):
    client = enable(monkeypatch)
    rate_limiter.reset()

    statuses = [
        client.post(f"{API}/auth/login", json={"key": "c" * 24}).status_code for _ in range(12)
    ]

    assert statuses[:10] == [401] * 10
    assert statuses[10:] == [429, 429]


def test_login_when_auth_disabled_is_a_noop():
    client = TestClient(app)

    response = client.post(f"{API}/auth/login", json={"key": "anything"})

    assert response.status_code == 200 and response.json()["auth_required"] is False
    assert "set-cookie" not in response.headers


# --- Identity in the audit trail -------------------------------------------------


def test_actor_recorded_in_patch_audit(monkeypatch, tmp_path):
    from uuid import uuid4

    from langchain_core.messages import AIMessage

    from app.agent.llm import ScriptedChatModel, tool_call_message
    from app.agent.report import REPORT_TOOL_NAME
    from app.patching.patches import PATCH_TOOL_NAME
    from app.services import run_service
    from app.services.run_service import run_manager

    monkeypatch.setattr(get_settings(), "workspace_root", tmp_path)
    workspace_id = str(uuid4())
    (tmp_path / workspace_id / "app").mkdir(parents=True)
    (tmp_path / workspace_id / "app" / "main.py").write_text("def add(a, b):\n    return a - b\n")
    model = ScriptedChatModel(
        [
            AIMessage("plan"),
            tool_call_message(
                REPORT_TOOL_NAME, {"summary": "bug", "relevant_files": ["app/main.py"]}
            ),
            tool_call_message(
                PATCH_TOOL_NAME,
                {
                    "summary": "fix",
                    "edits": [{"path": "app/main.py", "old_text": "a - b", "new_text": "a + b"}],
                },
            ),
        ]
    )
    monkeypatch.setattr(run_service, "create_chat_model", lambda: model)
    client = enable(monkeypatch)
    client.post(f"{API}/auth/login", json={"key": BOB})

    run = client.post(
        f"{API}/runs", json={"workspace_id": workspace_id, "task": "x", "mode": "fix"}
    )
    assert run.status_code == 202
    run_manager.wait(run.json()["id"])
    patch = client.get(f"{API}/runs/{run.json()['id']}/patches").json()[0]
    client.post(
        f"{API}/patches/{patch['id']}/approval",
        json={"decision": "approve", "diff_sha256": patch["diff_sha256"]},
    )
    client.post(f"{API}/patches/{patch['id']}/apply")
    client.get(f"{API}/patches/{patch['id']}/download")

    audit = client.get(f"{API}/patches/{patch['id']}/audit").json()
    assert [(a["action"], a["actor"]) for a in audit] == [
        ("approval", "bob"),
        ("apply", "bob"),
        ("download", "bob"),
    ]
