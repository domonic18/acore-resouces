"""文件出口的目录约束：SPA 回退、预览路由、管理员产物下载。

对应事故（2026-12-18 评审 P0）：SPA 回退未约束 `..`，配合容器内 project_root=/，
匿名请求 `/%2e%2e%2f..%2fworkspace%2fdata%2Facore_resource.db` 可下载账号库；
预览路由以 project_root 为界且不限后缀，任一 viewer 同样可读。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.files import _resolve_artifact_path
from app.api.preview import _resolve_source_path
from app.auth import security
from app.auth.security import AuthMiddleware, create_token
from app.core.config import settings
from app.main import _register_spa_route


@pytest.fixture
def static_app(tmp_path: Path) -> TestClient:
    static_root = tmp_path / "static"
    (static_root / "assets").mkdir(parents=True)
    (static_root / "index.html").write_text("<html>index</html>", encoding="utf-8")
    (static_root / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")

    app = FastAPI()
    _register_spa_route(app, static_root)
    return TestClient(app)


class TestSpaFallback:
    def test_serves_files_inside_static_root(self, static_app: TestClient) -> None:
        response = static_app.get("/assets/app.js")
        assert response.status_code == 200
        assert "console.log(1)" in response.text

    def test_unknown_route_falls_back_to_index(self, static_app: TestClient) -> None:
        response = static_app.get("/resources/mount/1")
        assert response.status_code == 200
        assert "index" in response.text

    def test_index_is_revalidated_and_hashed_assets_are_immutable(
        self, static_app: TestClient
    ) -> None:
        assert static_app.get("/").headers["cache-control"] == "no-cache"
        assert static_app.get("/resources/mount/1").headers["cache-control"] == "no-cache"
        asset = static_app.get("/assets/app.js")
        assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"

    @pytest.mark.parametrize(
        "path",
        [
            "/../secret.txt",
            "/%2e%2e/secret.txt",
            "/..%2fsecret.txt",
            "/assets/..%2f..%2fsecret.txt",
            "/%2e%2e%2f%2e%2e%2fsecret.txt",
        ],
    )
    def test_traversal_falls_back_to_index(self, static_app: TestClient, path: str) -> None:
        response = static_app.get(path)
        assert response.status_code == 200
        assert "secret" not in response.text
        assert "index" in response.text


@pytest.fixture
def roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    sources = tmp_path / "sources" / "mounts" / "deer"
    assets = tmp_path / "workspace" / "assets" / "mpq-cache" / "abc"
    for directory in (sources, assets):
        directory.mkdir(parents=True)
    (sources / "deer.m2").write_bytes(b"MD20")
    (sources / "deer.blp").write_bytes(b"BLP2")
    (sources / "deer.skin").write_bytes(b"skin")
    (assets / "icon.blp").write_bytes(b"BLP2")
    (tmp_path / "workspace" / "data").mkdir()
    (tmp_path / "workspace" / "data" / "acore_resource.db").write_bytes(b"SQLite format 3")
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / ".env").write_text("AUTH_JWT_SECRET=x", encoding="utf-8")

    monkeypatch.setattr(settings, "project_root", tmp_path)
    monkeypatch.setattr(settings, "sources_dir", tmp_path / "sources")
    monkeypatch.setattr(settings, "assets_dir", tmp_path / "workspace" / "assets")
    return tmp_path


class TestPreviewRoots:
    def test_allows_sources_and_asset_cache(self, roots: Path) -> None:
        assert _resolve_source_path(
            "sources/mounts/deer/deer.blp", suffixes=frozenset({".blp"})
        ).is_file()
        assert _resolve_source_path(
            "workspace/assets/mpq-cache/abc/icon.blp", suffixes=frozenset({".blp"})
        ).is_file()

    @pytest.mark.parametrize(
        "path",
        [
            "backend/.env",
            "workspace/data/acore_resource.db",
            "sources/../workspace/data/acore_resource.db",
            "sources/../../backend/.env",
            "/etc/passwd",
        ],
    )
    def test_rejects_paths_outside_allowlisted_roots(self, roots: Path, path: str) -> None:
        with pytest.raises(HTTPException) as exc_info:
            _resolve_source_path(path, suffixes=frozenset({".blp", ".env", ".db"}))
        assert exc_info.value.status_code == 403

    @pytest.mark.parametrize(
        "path", ["sources/mounts/deer/deer.m2", "sources/mounts/deer/note.txt"]
    )
    def test_rejects_disallowed_suffix(self, roots: Path, path: str) -> None:
        with pytest.raises(HTTPException) as exc_info:
            _resolve_source_path(path, suffixes=frozenset({".blp"}))
        assert exc_info.value.status_code == 403

    def test_webp_suffix_is_stripped_before_check(self, roots: Path) -> None:
        resolved = _resolve_source_path(
            "sources/mounts/deer/deer.blp.webp", suffixes=frozenset({".blp"})
        )
        assert resolved.name == "deer.blp"


class TestArtifactDownload:
    def test_allows_workspace_data_sources_docs(self, roots: Path) -> None:
        for path in (
            "workspace/data/notes.json",
            "data/resources/mounts/0001-x.yaml",
            "sources/mounts/deer/deer.m2",
            "docs/README.md",
        ):
            assert _resolve_artifact_path(path) == roots / path

    @pytest.mark.parametrize(
        "path",
        [
            "backend/.env",
            "backend/app/core/config.py",
            ".env",
            "workspace/../../etc/passwd",
            "/etc/passwd",
        ],
    )
    def test_rejects_paths_outside_artifact_roots(self, roots: Path, path: str) -> None:
        with pytest.raises(HTTPException) as exc_info:
            _resolve_artifact_path(path)
        assert exc_info.value.status_code == 403

    @pytest.mark.parametrize(
        "path",
        [
            "workspace/data/acore_resource.db",
            "workspace/data/acore_resource.db-wal",
            "workspace/data/.env",
            "workspace/data/.env.production",
        ],
    )
    def test_rejects_credentials_and_databases_inside_allowed_roots(
        self, roots: Path, path: str
    ) -> None:
        with pytest.raises(HTTPException) as exc_info:
            _resolve_artifact_path(path)
        assert exc_info.value.status_code == 403


class TestArtifactRequiresAdmin:
    def test_viewer_is_refused_by_prefix_rule(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            settings, "auth_jwt_secret", "unit-test-secret-0123456789abcdef-32bytes!"
        )
        # 中间件每请求回查账号库；单元测试不碰真实 SQLite，按 (角色, 版本, 生效权限) 固定应答
        accounts = {1: ("admin", 0, frozenset()), 2: ("viewer", 0, frozenset({"dist", "mount"}))}
        monkeypatch.setattr(security, "load_account_state", accounts.get)
        app = FastAPI()
        app.add_middleware(AuthMiddleware)

        @app.get("/api/files/artifact/{path:path}")
        def artifact(path: str) -> dict[str, str]:
            return {"ok": path}

        client = TestClient(app)
        viewer = create_token(2, "player", "viewer", frozenset({"dist", "mount"}))
        response = client.get(
            "/api/files/artifact/workspace/reports/x.json",
            headers={"Authorization": f"Bearer {viewer}"},
        )
        assert response.status_code == 403

        admin = create_token(1, "admin", "admin", frozenset())
        response = client.get(
            "/api/files/artifact/workspace/reports/x.json",
            headers={"Authorization": f"Bearer {admin}"},
        )
        assert response.status_code == 200
