"""预览 API 集成测试。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from tests.factories import make_costume, write_m2, write_resource, write_skin
from tests.unit.test_resource_preview import _write_native_dbc

client = TestClient(app)

SAMPLE_BLP = "sources/icons/interface/icons/inv_hippo_green.blp"
SAMPLE_MODEL_FOLDER = "ardenwealdstagmount影叶符文牡鹿"

# sources/ 原始资源不入库，缺失时（如 CI）跳过依赖真实资源的用例
_requires_blp_source = pytest.mark.skipif(
    not (settings.project_root / SAMPLE_BLP).exists(),
    reason=f"本地样本贴图不存在：{SAMPLE_BLP}",
)
_requires_model_source = pytest.mark.skipif(
    not (settings.sources_dir / "mounts" / SAMPLE_MODEL_FOLDER).exists(),
    reason=f"本地模型目录不存在：{SAMPLE_MODEL_FOLDER}",
)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "app": "acore-resouces"}


@_requires_blp_source
def test_preview_blp() -> None:
    response = client.get(f"/api/preview/blp/{SAMPLE_BLP}?size=64")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert len(response.content) > 0


@_requires_blp_source
def test_preview_blp_lossless() -> None:
    """?lossless=true 走独立无损缓存：响应为 VP8L，与有损输出字节不同。"""
    lossy = client.get(f"/api/preview/blp/{SAMPLE_BLP}")
    lossless = client.get(f"/api/preview/blp/{SAMPLE_BLP}?lossless=true")
    assert lossy.status_code == 200
    assert lossless.status_code == 200
    assert lossless.headers["content-type"] == "image/webp"
    assert b"VP8L" in lossless.content[:64]
    assert b"VP8L" not in lossy.content[:64]
    assert lossy.content != lossless.content


@_requires_blp_source
def test_preview_icon() -> None:
    response = client.get("/api/preview/icon/inv_hippo_green?size=64")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"


def test_preview_icon_not_found() -> None:
    response = client.get("/api/preview/icon/nonexistent_icon_xyz")
    assert response.status_code == 404


def test_get_resource_assets() -> None:
    response = client.get("/api/resources/mount/3/assets")
    assert response.status_code == 200
    data = response.json()
    assert data["model_folder"]
    assert "m2_files" in data
    assert "texture_files" in data


@_requires_model_source
def test_preview_model() -> None:
    response = client.get(f"/api/preview/model/{SAMPLE_MODEL_FOLDER}?resource_type=mount")
    assert response.status_code == 200
    data = response.json()
    assert data["model_folder"] == "ardenwealdstagmount影叶符文牡鹿"
    assert data["resource_type"] == "mount"
    assert data["status"] in ("available", "skin_missing")
    assert "metadata" in data
    assert "m2_files" in data
    assert "skin_files" in data
    assert "blp_files" in data
    assert "anim_files" in data
    assert "main_m2" in data


@_requires_model_source
def test_stream_m2_file() -> None:
    response = client.get(f"/api/preview/model/{SAMPLE_MODEL_FOLDER}?resource_type=mount")
    assert response.status_code == 200
    data = response.json()
    assert data["main_m2"]

    response = client.get(f"/api/preview/m2/ardenwealdstagmount影叶符文牡鹿/file/{data['main_m2']}")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert len(response.content) > 0
    assert response.content[:4] == b"MD20"


def test_stream_m2_file_not_found() -> None:
    response = client.get(
        "/api/preview/m2/ardenwealdstagmount影叶符文牡鹿/file/sources/mounts/nonexistent.m2"
    )
    assert response.status_code == 404


def test_preview_model_not_found() -> None:
    response = client.get("/api/preview/model/__nonexistent_model__")
    assert response.status_code == 404


def test_illegal_path() -> None:
    from fastapi import HTTPException

    from app.api.preview import _resolve_source_path

    with pytest.raises(HTTPException) as exc_info:
        _resolve_source_path("../etc/passwd", suffixes=frozenset({".blp", ".passwd"}))
    assert exc_info.value.status_code == 403


def test_account_database_is_outside_preview_roots() -> None:
    """评审 P0-2：账号库曾在 project_root 界内可被任一 viewer 读取。"""
    from fastapi import HTTPException

    from app.api.preview import _resolve_source_path

    with pytest.raises(HTTPException) as exc_info:
        _resolve_source_path("workspace/data/acore_resource.db", suffixes=frozenset({".db"}))
    assert exc_info.value.status_code == 403


def test_preview_resource_native_costume(
    resource_workspace: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """原生变装经 /api/preview/resource 返回 native-{display_id} 模型与贴图变体槽。"""
    dbc_dir = resource_workspace["root"] / "dbc"
    _write_native_dbc(dbc_dir)
    monkeypatch.setattr(settings, "wow_dbc_dir", dbc_dir)
    write_resource(resource_workspace["resources"], make_costume(1))

    folder = resource_workspace["sources"] / "costumes" / "native-16174"
    folder.mkdir(parents=True)
    write_m2(folder / "FleshGolem.m2", textures=[(0, "FleshGolem\\FleshGolemSkinGray1.blp")])
    write_skin(folder / "FleshGolem00.skin")
    (folder / "FleshGolemSkinGray1.blp").write_bytes(b"dummy")

    response = client.get("/api/preview/resource/costume/1")
    assert response.status_code == 200
    data = response.json()
    assert data["model_folder"] == "native-16174"
    assert data["resource_type"] == "costume"
    assert data["status"] == "available"
    assert data["main_m2"] == "sources/costumes/native-16174/FleshGolem.m2"
    assert data["texture_variations"] == ["FleshGolemSkinGray1", "FleshGolemSkinGray2", ""]

    assets = client.get("/api/resources/costume/1/assets")
    assert assets.status_code == 200
    assets_data = assets.json()
    assert assets_data["model_folder"] == "native-16174"
    assert assets_data["exists"] is True
    assert any(item["name"] == "FleshGolem.m2" for item in assets_data["m2_files"])


def test_preview_resource_native_costume_without_extracted_files(
    resource_workspace: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """本地 DBC 能解析形态但未提取模型时返回 not_found + 提取提示。"""
    dbc_dir = resource_workspace["root"] / "dbc"
    _write_native_dbc(dbc_dir)
    monkeypatch.setattr(settings, "wow_dbc_dir", dbc_dir)
    write_resource(resource_workspace["resources"], make_costume(1))

    response = client.get("/api/preview/resource/costume/1")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "not_found"
    assert data["model_folder"] == "native-16174"
    assert "sources/costumes/native-16174" in data["message"]
    assert data["texture_variations"] == ["FleshGolemSkinGray1", "FleshGolemSkinGray2", ""]


def test_preview_resource_unresolved_display_and_errors(
    resource_workspace: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """本地 DBC 查不到形态返回 not_found；未知类型 400，资源不存在 404。"""
    monkeypatch.setattr(settings, "wow_dbc_dir", resource_workspace["root"] / "empty-dbc")
    unresolved = make_costume(2)
    unresolved.costume.display_id = 999999
    write_resource(resource_workspace["resources"], unresolved)

    response = client.get("/api/preview/resource/costume/2")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "not_found"
    assert data["model_folder"] == "native-999999"
    assert "无法在本地 CreatureDisplayInfo.dbc 解析形态：999999" in data["message"]
    assert "texture_variations" not in data

    assert client.get("/api/preview/resource/unknown/1").status_code == 400
    assert client.get("/api/preview/resource/costume/999").status_code == 404
