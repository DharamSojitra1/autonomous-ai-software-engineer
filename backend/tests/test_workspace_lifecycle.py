import os
import time
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.services.workspace_service import (
    InvalidWorkspaceIdError,
    WorkspaceNotFoundError,
    cleanup_expired_workspaces,
    delete_workspace,
    get_workspace_info,
    resolve_workspace,
)

client = TestClient(app)


@pytest.fixture
def root(tmp_path: Path, monkeypatch) -> Path:
    settings = get_settings()
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    monkeypatch.setattr(settings, "workspace_ttl_hours", 24)
    return tmp_path


def make_workspace(root: Path, files: dict[str, str] | None = None, age_hours: float = 0) -> str:
    workspace_id = str(uuid4())
    path = root / workspace_id
    path.mkdir()
    for name, content in (files or {}).items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
    if age_hours:
        old = time.time() - age_hours * 3600
        os.utime(path, (old, old))
    return workspace_id


# --- service ---------------------------------------------------------------


def test_resolve_workspace_rejects_invalid_id(root: Path):
    with pytest.raises(InvalidWorkspaceIdError):
        resolve_workspace("../etc")


def test_resolve_workspace_missing(root: Path):
    with pytest.raises(WorkspaceNotFoundError):
        resolve_workspace(str(uuid4()))


def test_workspace_info_counts_visible_files_only(root: Path):
    workspace_id = make_workspace(
        root, {"main.py": "abc", "pkg/util.py": "de", ".env": "SECRET=1", ".git/HEAD": "x"}
    )

    info = get_workspace_info(workspace_id)

    assert info.workspace_id == workspace_id
    assert info.file_count == 2
    assert info.total_size_bytes == 5
    assert info.expires_at == pytest.approx(info.last_modified + 24 * 3600)


def test_delete_workspace_removes_directory(root: Path):
    workspace_id = make_workspace(root, {"main.py": "x"})

    delete_workspace(workspace_id)

    assert not (root / workspace_id).exists()


def test_cleanup_removes_only_expired_uuid_directories(root: Path):
    expired = make_workspace(root, {"a.py": "x"}, age_hours=48)
    fresh = make_workspace(root, {"b.py": "y"})

    other_dir = root / "keep-me"
    other_dir.mkdir()
    old = time.time() - 48 * 3600
    os.utime(other_dir, (old, old))
    stray_file = root / "notes.txt"
    stray_file.write_text("keep", encoding="utf-8")
    os.utime(stray_file, (old, old))

    deleted = cleanup_expired_workspaces()

    assert deleted == [expired]
    assert not (root / expired).exists()
    assert (root / fresh).is_dir()
    assert other_dir.is_dir()
    assert stray_file.is_file()


def test_cleanup_disabled_when_ttl_not_positive(root: Path, monkeypatch):
    monkeypatch.setattr(get_settings(), "workspace_ttl_hours", 0)
    expired = make_workspace(root, age_hours=1000)

    assert cleanup_expired_workspaces() == []
    assert (root / expired).is_dir()


def test_cleanup_does_not_follow_symlinked_workspace(root: Path, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (outside / "important.txt").write_text("keep", encoding="utf-8")
    link = root / str(uuid4())

    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not permitted on this system.")

    cleanup_expired_workspaces(now=time.time() + 10_000 * 3600)

    assert (outside / "important.txt").is_file()


# --- API -------------------------------------------------------------------


def test_get_workspace_info_api(root: Path):
    workspace_id = make_workspace(root, {"main.py": "print(1)\n"})

    response = client.get(f"/api/v1/workspaces/{workspace_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["workspace_id"] == workspace_id
    assert data["file_count"] == 1
    assert data["total_size_bytes"] == len(b"print(1)\n")
    assert "expires_at" in data and "last_modified" in data


def test_delete_workspace_api(root: Path):
    workspace_id = make_workspace(root, {"main.py": "x"})

    response = client.delete(f"/api/v1/workspaces/{workspace_id}")

    assert response.status_code == 204
    assert not (root / workspace_id).exists()
    assert client.get(f"/api/v1/workspaces/{workspace_id}").status_code == 404


@pytest.mark.parametrize("method", ["get", "delete"])
def test_workspace_api_invalid_and_missing_ids(root: Path, method: str):
    call = getattr(client, method)

    assert call("/api/v1/workspaces/not-a-uuid").status_code == 400
    assert call(f"/api/v1/workspaces/{uuid4()}").status_code == 404


def test_read_file_api_line_range(root: Path):
    workspace_id = make_workspace(root, {"main.py": "a\nb\nc\n"})

    response = client.get(
        f"/api/v1/workspaces/{workspace_id}/file",
        params={"path": "main.py", "start_line": 2, "end_line": 3},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["content"] == "b\nc\n"
    assert (data["start_line"], data["end_line"], data["total_lines"]) == (2, 3, 3)
    assert data["redactions"] == 0


def test_read_file_api_rejects_bad_range(root: Path):
    workspace_id = make_workspace(root, {"main.py": "a\n"})
    url = f"/api/v1/workspaces/{workspace_id}/file"

    assert client.get(url, params={"path": "main.py", "start_line": 0}).status_code == 422
    assert client.get(url, params={"path": "main.py", "start_line": 5}).status_code == 400


def test_startup_cleans_expired_workspaces(root: Path):
    expired = make_workspace(root, age_hours=48)

    with TestClient(app):
        pass

    assert not (root / expired).exists()


# --- ZIP compression ratio -------------------------------------------------


def test_upload_rejects_suspicious_compression_ratio(root: Path):
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("bomb.txt", "0" * (2 * 1024 * 1024))

    response = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("bomb.zip", buffer.getvalue(), "application/zip")},
    )

    assert response.status_code == 400
    assert "compression ratio" in response.json()["detail"]
    assert list(root.iterdir()) == []


def test_upload_accepts_normal_compressed_source(root: Path):
    buffer = BytesIO()
    source = "\n".join(f"def func_{i}(x):\n    return x * {i}\n" for i in range(200))
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("src/module.py", source)

    response = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("repo.zip", buffer.getvalue(), "application/zip")},
    )

    assert response.status_code == 201


def test_cleanup_skips_busy_workspaces(tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    busy, idle = str(uuid4()), str(uuid4())
    (tmp_path / busy).mkdir()
    (tmp_path / idle).mkdir()

    deleted = cleanup_expired_workspaces(
        now=time.time() + 10_000 * 3600, is_busy=lambda w: w == busy
    )

    assert deleted == [idle]
    assert (tmp_path / busy).is_dir()


def test_periodic_cleanup_runs_and_survives_errors(monkeypatch):
    import asyncio

    import app.main as main_module

    calls = []

    def fake_cleanup(is_busy=None):
        calls.append(is_busy)
        if len(calls) == 1:
            raise OSError("disk hiccup")
        return []

    monkeypatch.setattr(main_module, "cleanup_expired_workspaces", fake_cleanup)

    async def scenario():
        task = asyncio.create_task(main_module._periodic_cleanup(0.01))
        while len(calls) < 2:
            await asyncio.sleep(0.01)
        task.cancel()

    asyncio.run(asyncio.wait_for(scenario(), timeout=5))

    assert len(calls) >= 2
    assert calls[0] == main_module.run_manager.has_active_run
