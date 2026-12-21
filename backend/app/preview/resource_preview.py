"""资源级预览目标解析：自定义模型与原生 display 变装统一到同一模型目录约定。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.core.config import settings
from app.preview.asset_resolver import resolve_resource_dir
from app.preview.char_sections import resolve_char_texture_slots
from app.preview.m2_reader import m2_metadata_to_dict, read_m2_metadata
from app.preview.native_display import resolve_native_display
from app.preview.texture_variations import TEXTURE_VARIATION_FIELDS
from app.schemas.preview import (
    CompositeLayerOut,
    M2MetadataOut,
    ModelPreviewOut,
    PreviewResourceType,
    TextureSlotOut,
)
from app.schemas.resource import Costume, Resource

TextureVariationSlots = tuple[str, str, str]


@dataclass(frozen=True)
class PreviewTarget:
    """资源对应的预览目标：模型目录与（可选）三个贴图替换槽。"""

    model_folder: str
    resource_type: PreviewResourceType
    resource_dir: Path
    model_name: str | None = None
    texture_variations: TextureVariationSlots | None = None
    native: bool = False
    extended_display_info_id: int | None = None


def variation_slots_from_resource(resource: Resource) -> TextureVariationSlots:
    """读取资源 YAML 的 CreatureDisplayInfo 贴图变体槽（未配置为空字符串）。

    Args:
        resource: 资源对象。

    Returns:
        三个槽位名称的元组。
    """
    info = resource.dbc.creature_display_info
    slots = [str(getattr(info, field, None) or "").strip() for field in TEXTURE_VARIATION_FIELDS]
    return (slots[0], slots[1], slots[2])


def resolve_preview_target(resource: Resource) -> PreviewTarget | None:
    """解析资源的预览目标。

    自定义模型款按 ``model_folder`` 定位；变装原生 display 款经本地
    CreatureDisplayInfo 反查形态模型，约定模型文件在
    ``sources/costumes/native-{display_id}/``。

    Args:
        resource: 资源对象。

    Returns:
        预览目标；原生变装在本地 DBC 查不到该形态时返回 None。
    """
    if resource.model_folder:
        return PreviewTarget(
            model_folder=resource.model_folder,
            resource_type=resource.resource_type,
            resource_dir=resolve_resource_dir(
                resource.resource_type,
                resource.model_folder,
                getattr(resource, "asset_root", None),
            ),
            model_name=resource.dbc.creature_model_data.model_name,
            texture_variations=variation_slots_from_resource(resource),
        )
    if not isinstance(resource, Costume):
        return None
    native = resolve_native_display(resource.costume.display_id)
    if native is None:
        return None
    return PreviewTarget(
        model_folder=native.model_folder,
        resource_type="costume",
        resource_dir=native.resource_dir,
        model_name=native.model_name,
        texture_variations=native.texture_variations,
        native=True,
        extended_display_info_id=native.extended_display_info_id,
    )


def list_files_by_extensions(directory: Path, extensions: set[str]) -> list[Path]:
    """大小写不敏感地收集目录下指定扩展名的文件（按路径排序）。"""
    ext_lower = {ext.lower() for ext in extensions}
    return sorted(p for p in directory.rglob("*") if p.is_file() and p.suffix.lower() in ext_lower)


def select_main_m2(m2_files: list[Path], model_name: str | None = None) -> Path:
    """选择主视图 .m2：优先匹配 ModelName 词干，否则取最短且排除 _lod/_saddle 的文件。"""
    if model_name:
        target_stem = Path(model_name.replace("\\", "/")).stem.lower()
        for m2 in m2_files:
            if m2.stem.lower() == target_stem:
                return m2
    return min(
        (m2 for m2 in m2_files if all(s not in m2.stem.lower() for s in ("_lod", "_saddle"))),
        key=lambda p: len(p.name),
        default=min(m2_files, key=lambda p: len(p.name)),
    )


def _with_variations(preview: ModelPreviewOut, variations: list[str] | None) -> ModelPreviewOut:
    """仅在提供贴图替换槽时写入字段（``exclude_unset`` 下缺省不出现在响应里）。"""
    if variations is None:
        return preview
    return preview.model_copy(update={"texture_variations": variations})


def _texture_slots_out(
    extended_display_info_id: int | None, resource_dir: Path, metadata: M2MetadataOut
) -> list[TextureSlotOut]:
    """玩家种族模型：按 M2 贴图表用到的类型解析 CharSections 合成配方。"""
    if extended_display_info_id is None:
        return []
    slots = resolve_char_texture_slots(
        extended_display_info_id, resource_dir, {texture.type for texture in metadata.textures}
    )
    return [
        TextureSlotOut(
            texture_type=slot.texture_type,
            width=slot.width,
            height=slot.height,
            layers=[
                CompositeLayerOut(
                    path=str(layer.path.relative_to(settings.project_root)),
                    x=layer.x,
                    y=layer.y,
                    width=layer.width,
                    height=layer.height,
                )
                for layer in slot.layers
            ],
        )
        for slot in slots
    ]


def not_found_preview(
    model_folder: str,
    resource_type: PreviewResourceType,
    message: str,
    *,
    texture_variations: list[str] | None = None,
) -> ModelPreviewOut:
    """构造 ``status=not_found`` 的预览响应。"""
    preview = ModelPreviewOut(
        model_folder=model_folder,
        resource_type=resource_type,
        status="not_found",
        m2_files=[],
        skin_files=[],
        blp_files=[],
        anim_files=[],
        metadata=None,
        message=message,
    )
    return _with_variations(preview, texture_variations)


def build_model_preview(target: PreviewTarget) -> ModelPreviewOut:
    """按预览目标构建 M2 元数据、贴图列表与文件清单。

    Args:
        target: 预览目标（``texture_variations`` 非 None 时响应携带贴图替换槽）。

    Returns:
        预览响应；目录不存在或没有 .m2 时返回 ``not_found`` 状态。

    Raises:
        ValueError: M2 头部无法解析。
        FileNotFoundError: 读取主 .m2 时文件消失。
    """
    resource_dir = target.resource_dir
    variations = (
        [str(slot) for slot in target.texture_variations]
        if target.texture_variations is not None
        else None
    )
    if not resource_dir.exists():
        return not_found_preview(
            target.model_folder,
            target.resource_type,
            f"模型目录不存在：{target.model_folder}",
            texture_variations=variations,
        )
    m2_files = list_files_by_extensions(resource_dir, {".m2"})
    if not m2_files:
        return not_found_preview(
            target.model_folder,
            target.resource_type,
            "未找到 .m2 文件",
            texture_variations=variations,
        )

    main_m2 = select_main_m2(m2_files, target.model_name)
    skin_files = list_files_by_extensions(resource_dir, {".skin"})
    blp_files = list_files_by_extensions(resource_dir, {".blp"})
    anim_files = list_files_by_extensions(resource_dir, {".anim"})
    metadata = read_m2_metadata(main_m2)

    status: Literal["available", "skin_missing"] = "available" if skin_files else "skin_missing"
    metadata_out = M2MetadataOut.model_validate(m2_metadata_to_dict(metadata))
    preview = ModelPreviewOut(
        model_folder=target.model_folder,
        resource_type=target.resource_type,
        status=status,
        m2_files=[str(p.relative_to(settings.project_root)) for p in m2_files],
        main_m2=str(main_m2.relative_to(settings.project_root)),
        skin_files=[str(p.relative_to(settings.project_root)) for p in skin_files],
        blp_files=[str(p.relative_to(settings.project_root)) for p in blp_files],
        anim_files=[str(p.relative_to(settings.project_root)) for p in anim_files],
        metadata=metadata_out,
    )
    texture_slots = _texture_slots_out(target.extended_display_info_id, resource_dir, metadata_out)
    if texture_slots:
        preview = preview.model_copy(update={"texture_slots": texture_slots})
    return _with_variations(preview, variations)
