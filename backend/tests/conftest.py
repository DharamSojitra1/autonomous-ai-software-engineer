import pytest

from app.config import get_settings


@pytest.fixture(autouse=True)
def isolated_database(tmp_path_factory, monkeypatch):
    """Keep every test away from the real data/app.db."""
    db_dir = tmp_path_factory.mktemp("db")
    monkeypatch.setattr(get_settings(), "database_path", db_dir / "app.db")
    yield


@pytest.fixture(autouse=True)
def no_automatic_sandbox_runs(monkeypatch):
    """Fix-mode runs would otherwise probe the machine's Docker; tests opt in with a fake."""
    monkeypatch.setattr(get_settings(), "sandbox_run_patch_tests", False)


@pytest.fixture(autouse=True)
def no_rate_limits(monkeypatch):
    """Rate limiting has its own tests; elsewhere many requests come from one test client."""
    from app.core.rate_limit import rate_limiter

    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 0)
    monkeypatch.setattr(get_settings(), "rate_limit_write_per_minute", 0)
    rate_limiter.reset()
