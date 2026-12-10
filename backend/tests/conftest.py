import pytest

from app.config import get_settings


@pytest.fixture(autouse=True)
def isolated_database(tmp_path_factory, monkeypatch):
    """Keep every test away from the real data/app.db."""
    db_dir = tmp_path_factory.mktemp("db")
    monkeypatch.setattr(get_settings(), "database_path", db_dir / "app.db")
    yield
