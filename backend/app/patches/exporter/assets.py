"""补丁资源的 assets.json 快照生成。"""

from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.preview.asset_resolver import resolve_resource_assets
from app.preview.texture_variations import TEXTURE_VARIATION_FIELDS
from app.resources.asset_closure import compute_closure
from app.schemas.resource import Resource


def _asset_file_to_dict(asset: Any) -> dict[str, str]:
    """将 AssetFile 转为字典。"""
    return {
        "name": asset.name,
        "relative_path": asset.relative_path,
        "file_type": asset.file_type,
    }


def build_assets_json(resource: Resource) -> dict[str, Any]:
    """生成 assets.json 内容。"""
    assets = resolve_resource_assets(resource)
    source_dir = (
        assets.resource_dir.relative_to(settings.project_root)
        if assets.resource_dir.exists()
        else None
    )
    closure = compute_closure(resource)

    return {
        "resource_type": resource.resource_type,
        "resource_id": resource.id,
        "model_folder": resource.model_folder,
        "source_dir": str(source_dir) if source_dir else None,
        "exists": assets.exists,
        "model_name": resource.dbc.creature_model_data.model_name,
        "texture_variations": [
            resource.dbc.creature_display_info.model_dump().get(field)
            for field in TEXTURE_VARIATION_FIELDS
        ],
        "m2_files": [_asset_file_to_dict(f) for f in assets.m2_files],
        "blp_files": [_asset_file_to_dict(f) for f in assets.texture_files],
        "matched_textures": [_asset_file_to_dict(f) for f in assets.matched_textures],
        "image_files": [_asset_file_to_dict(f) for f in assets.image_files],
        "icon_files": [_asset_file_to_dict(f) for f in assets.icon_files],
        "anim_files": [_asset_file_to_dict(f) for f in assets.anim_files],
        # 客户端文件闭包：补丁只发这些（模型 → 皮肤 → 贴图 → 外部动画）。
        # 闭包解析不出来时 resolved=False，打包退回整目录复制（旧行为）。
        "closure_resolved": closure.model_file is not None,
        "client_files": [
            {
                "relative_path": str(item.source.relative_to(settings.project_root)),
                "mpq_path": item.mpq_path,
            }
            for item in closure.files
        ],
        "closure_missing": closure.missing,
        "closure_unused_missing": closure.unused_missing,
        "closure_excluded": closure.excluded,
    }
