"""资源文件解析服务单元测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.preview.asset_resolver import (
    list_asset_files,
    resolve_resource_assets,
    resolve_resource_dir,
    resolve_textures_by_variation,
)
from app.schemas.resource import Mount, OfficialDbInfo


def test_resolve_resource_dir() -> None:
    path = resolve_resource_dir("mount", "test_folder")
    assert "mounts" in str(path)
    assert "test_folder" in str(path)


def test_list_asset_files_empty() -> None:
    assert list_asset_files(Path("/nonexistent/path")) == []


def test_resolve_resource_assets_for_missing_dir() -> None:
    resource = Mount(
        id=99999,
        model_folder="__missing_folder_for_test__",
        official_db=OfficialDbInfo(),
    )
    assets = resolve_resource_assets(resource)
    assert assets.exists is False
    assert assets.m2_files == []


def test_native_costume_assets_preview_opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """原生变装默认保持导出语义（无模型目录）；预览开关开启后映射 native-{id} 目录。"""
    from app.core.config import settings
    from app.preview import asset_resolver
    from app.preview.native_display import NativeDisplayInfo
    from tests.factories import make_costume

    monkeypatch.setattr(settings, "sources_dir", tmp_path)
    folder = tmp_path / "costumes" / "native-16174"
    folder.mkdir(parents=True)
    (folder / "FleshGolem.m2").write_bytes(b"dummy")
    (folder / "FleshGolemSkinGray1.blp").write_bytes(b"dummy")
    info = NativeDisplayInfo(
        display_id=16174,
        model_id=156,
        model_name="FleshGolem.m2",
        texture_variations=("FleshGolemSkinGray1", "", ""),
        model_folder="native-16174",
        resource_dir=folder,
    )
    monkeypatch.setattr(asset_resolver, "resolve_native_display", lambda _display_id: info)
    resource = make_costume(1)

    default_assets = resolve_resource_assets(resource)
    assert default_assets.model_folder is None
    assert default_assets.m2_files == []

    preview_assets = resolve_resource_assets(resource, include_native_preview=True)
    assert preview_assets.model_folder == "native-16174"
    assert [item.name for item in preview_assets.m2_files] == ["FleshGolem.m2"]
    assert [item.name for item in preview_assets.matched_textures] == ["FleshGolemSkinGray1.blp"]


def test_resolve_textures_by_variation(tmp_path: Path) -> None:
    # 创建临时目录结构
    resource_dir = tmp_path / "mounts" / "test_mount"
    resource_dir.mkdir(parents=True)
    (resource_dir / "skin_blue.blp").write_text("dummy")
    (resource_dir / "skin_red.blp").write_text("dummy")

    from app.core.config import settings

    original_sources = settings.sources_dir
    settings.sources_dir = tmp_path
    try:
        results = resolve_textures_by_variation("mount", "test_mount", ["blue", "red"])
        assert len(results) == 2
        assert any("blue" in str(r) for r in results)
        assert any("red" in str(r) for r in results)
    finally:
        settings.sources_dir = original_sources
