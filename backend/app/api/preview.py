"""预览服务 REST API 路由。"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Literal, cast

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from app.core.config import settings
from app.models.resource_registry import ALL_RESOURCE_TYPES
from app.preview.asset_resolver import resolve_resource_dir
from app.preview.composite import CompositeLayer, get_or_create_composite
from app.preview.icon_index import find_icon_path, refresh_icon_index
from app.preview.resource_preview import (
    PreviewTarget,
    build_model_preview,
    list_files_by_extensions,
    not_found_preview,
    resolve_preview_target,
)
from app.preview.thumbnail_cache import get_or_create_thumbnail
from app.resources import store as resource_store
from app.schemas.preview import ModelPreviewOut, PreviewResourceType
from app.schemas.resource import Costume, Item

router = APIRouter(prefix="/api/preview", tags=["preview"])
logger = logging.getLogger(__name__)

# 预览路由对任一有资源查看权限的账号开放，可读取的范围只限原始资源与运行时
# 图片缓存（缩略图 / MPQ 提取缓存）。补丁产物、报告、账号库等走管理员的
# /api/files/artifact；根目录绝不能用 project_root——容器里它是 /。
STREAM_SUFFIXES = frozenset({".m2", ".skin", ".anim"})
IMAGE_SUFFIXES = frozenset({".blp", ".png", ".gif", ".jpg", ".jpeg", ".webp"})
RESOURCE_TYPES: tuple[PreviewResourceType, ...] = cast(
    tuple[PreviewResourceType, ...], ALL_RESOURCE_TYPES
)


def _preview_roots() -> tuple[Path, ...]:
    return (settings.sources_dir.resolve(), settings.assets_dir.resolve())


def _resolve_source_path(path: str, *, suffixes: frozenset[str]) -> Path:
    """把项目根相对路径解析为允许目录内的文件，并限制文件类型。

    Args:
        path: 项目根相对路径。
        suffixes: 允许的文件后缀（小写）。

    Raises:
        HTTPException: 后缀不允许（403）、越出允许目录（403）。
    """
    # 去除可能的 .webp 后缀（缓存路径命中时前端可能误传）
    raw = path
    raw = raw.removesuffix(".webp")

    requested = (settings.project_root / raw).resolve()
    if requested.suffix.lower() not in suffixes:
        raise HTTPException(status_code=403, detail="不支持的文件类型")
    if not any(requested.is_relative_to(root) for root in _preview_roots()):
        raise HTTPException(status_code=403, detail="非法路径")
    return requested


@router.get("/blp/{path:path}")
def preview_blp(
    path: str,
    size: int | None = Query(None, ge=16, le=2048, description="缩略图尺寸"),
    lossless: bool = Query(False, description="无损 WebP（3D 模型贴图用，文件更大）"),
) -> FileResponse:
    """预览 .blp 贴图文件，支持生成指定尺寸的 WebP 缩略图。"""
    source_path = _resolve_source_path(path, suffixes=frozenset({".blp"}))
    if not source_path.exists():
        raise HTTPException(status_code=404, detail=f"文件不存在：{path}")

    try:
        if size is None:
            # 原图输出为 WebP
            cache_path = get_or_create_thumbnail(
                source_path, size=(4096, 4096), quality=95, lossless=lossless
            )
        else:
            cache_path = get_or_create_thumbnail(source_path, size=(size, size))
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=f"无法解码 BLP：{exc}") from exc

    return FileResponse(cache_path, media_type="image/webp")


_COMPOSITE_MAX_SIZE = 4096
_COMPOSITE_MAX_LAYERS = 8
_COMPOSITE_LAYER_PATTERN = re.compile(
    r"^(?P<path>.+?)@(?P<x>\d+),(?P<y>\d+),(?P<w>\d+),(?P<h>\d+)$"
)


@router.get("/composite")
def preview_composite(
    width: int = Query(..., ge=1, le=_COMPOSITE_MAX_SIZE, alias="w"),
    height: int = Query(..., ge=1, le=_COMPOSITE_MAX_SIZE, alias="h"),
    layer: list[str] = Query(default=[]),
) -> FileResponse:
    """按层列表合成无损 WebP（玩家种族模型的贴图类型槽，配方来自 ``texture_slots``）。

    每层格式 ``{项目根相对 .blp 路径}@{x},{y},{宽},{高}``，自底向上叠放。
    """
    if len(layer) > _COMPOSITE_MAX_LAYERS:
        raise HTTPException(status_code=422, detail="图层数量超过上限")
    layers: list[CompositeLayer] = []
    for raw in layer:
        match = _COMPOSITE_LAYER_PATTERN.match(raw)
        if match is None or int(match["w"]) < 1 or int(match["h"]) < 1:
            raise HTTPException(status_code=422, detail=f"图层格式错误：{raw}")
        source_path = _resolve_source_path(match["path"], suffixes=frozenset({".blp"}))
        if not source_path.is_file():
            raise HTTPException(status_code=404, detail=f"文件不存在：{match['path']}")
        layers.append(
            CompositeLayer(
                path=source_path,
                x=int(match["x"]),
                y=int(match["y"]),
                width=int(match["w"]),
                height=int(match["h"]),
            )
        )

    try:
        cache_path = get_or_create_composite((width, height), tuple(layers))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"文件不存在：{exc}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"无法合成贴图：{exc}") from exc
    return FileResponse(cache_path, media_type="image/webp")


@router.get("/file/{path:path}")
def preview_file(path: str) -> FileResponse:
    """预览原始资源文件：图片原样返回，M2/skin/anim 以字节流返回供前端解析。

    管理员查看补丁产物、MPQ 提取缓存等任意文件请走 /api/files/artifact。
    """
    source_path = _resolve_source_path(path, suffixes=IMAGE_SUFFIXES | STREAM_SUFFIXES)
    if not source_path.is_file():
        raise HTTPException(status_code=404, detail=f"文件不存在：{path}")

    media_type = _guess_media_type(source_path.suffix)
    if media_type is None and source_path.suffix.lower() in STREAM_SUFFIXES:
        media_type = "application/octet-stream"
    return FileResponse(source_path, media_type=media_type)


def _guess_media_type(suffix: str) -> str | None:
    mapping = {
        ".png": "image/png",
        ".gif": "image/gif",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }
    return mapping.get(suffix.lower())


@router.get("/icon/{icon_name}")
def preview_icon(
    icon_name: str,
    size: int | None = Query(None, ge=16, le=2048),
) -> FileResponse:
    """根据图标名称预览对应的 .blp 文件。"""
    icon_path = find_icon_path(icon_name)
    if not icon_path or not icon_path.exists():
        raise HTTPException(status_code=404, detail=f"未找到图标：{icon_name}")

    try:
        if size is None:
            cache_path = get_or_create_thumbnail(icon_path, size=(4096, 4096), quality=95)
        else:
            cache_path = get_or_create_thumbnail(icon_path, size=(size, size))
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=f"无法解码图标：{exc}") from exc

    return FileResponse(cache_path, media_type="image/webp")


@router.get("/icons")
def list_icons() -> list[str]:
    """返回所有可用的图标名称列表。"""
    icons = sorted(refresh_icon_index().keys())
    logger.info("/api/preview/icons 返回 %d 个图标", len(icons))
    return icons


@router.get(
    "/model/{model_folder:path}", response_model=ModelPreviewOut, response_model_exclude_unset=True
)
def preview_model(
    model_folder: str,
    resource_type: str | None = Query(None, description="资源类型：mount/pet/npc/costume"),
    asset_root: Literal["costumes", "npcs"] | None = Query(
        None, description="变装资产根目录：costumes / npcs（缺省按资源类型派生）"
    ),
) -> ModelPreviewOut:
    """获取 M2 模型元数据、贴图列表与 skin 文件列表，用于前端原生 M2 渲染。"""
    if resource_type is None:
        # 依次尝试 mounts/pets/npcs/costumes 定位 model_folder
        for candidate in RESOURCE_TYPES:
            candidate_root = asset_root if candidate == "costume" else None
            resource_dir = resolve_resource_dir(candidate, model_folder, candidate_root)
            if list_files_by_extensions(resource_dir, {".m2"}):
                resource_type = candidate
                break

    if resource_type is None:
        raise HTTPException(status_code=404, detail=f"未找到模型目录：{model_folder}")

    if resource_type not in RESOURCE_TYPES:
        raise HTTPException(status_code=400, detail=f"不支持的资源类型：{resource_type}")

    resource_dir = resolve_resource_dir(
        resource_type, model_folder, asset_root if resource_type == "costume" else None
    )
    if not resource_dir.resolve().is_relative_to(settings.sources_dir.resolve()):
        raise HTTPException(status_code=403, detail="非法路径")
    if not resource_dir.exists():
        raise HTTPException(status_code=404, detail=f"模型目录不存在：{model_folder}")

    target = PreviewTarget(
        model_folder=model_folder,
        resource_type=resource_type,
        resource_dir=resource_dir,
    )
    try:
        return build_model_preview(target)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=f"无法解析 M2：{exc}") from exc


@router.get(
    "/resource/{resource_type}/{resource_id}",
    response_model=ModelPreviewOut,
    response_model_exclude_unset=True,
)
def preview_resource(resource_type: str, resource_id: int) -> ModelPreviewOut:
    """按资源解析预览目标并返回 M2 预览数据（自定义模型与变装原生形态统一入口）。"""
    if resource_type not in RESOURCE_TYPES:
        raise HTTPException(status_code=400, detail=f"不支持的资源类型：{resource_type}")
    typed_type = resource_type
    resource = resource_store.load_resource(resource_type, resource_id)
    if resource is None:
        raise HTTPException(status_code=404, detail=f"未找到 {resource_type} ID={resource_id}")

    target = resolve_preview_target(resource)
    if target is None:
        if isinstance(resource, Item):
            return not_found_preview("", typed_type, "物品无 3D 模型预览")
        display_id = resource.costume.display_id if isinstance(resource, Costume) else None
        folder = f"native-{display_id}" if display_id is not None else ""
        return not_found_preview(
            folder,
            typed_type,
            f"无法在本地 CreatureDisplayInfo.dbc 解析形态：{display_id}",
        )

    if not target.resource_dir.resolve().is_relative_to(settings.sources_dir.resolve()):
        raise HTTPException(status_code=403, detail="非法路径")
    if target.native and not target.resource_dir.exists():
        return not_found_preview(
            target.model_folder,
            typed_type,
            f"模型目录不存在：{target.model_folder}"
            f"（可将客户端模型文件提取到 sources/costumes/{target.model_folder} 目录）",
            texture_variations=[str(slot) for slot in target.texture_variations or ()],
        )
    try:
        return build_model_preview(target)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=f"无法解析 M2：{exc}") from exc


@router.get("/m2/{model_folder:path}/file/{relative_path:path}")
def stream_m2_file(
    model_folder: str,  # noqa: ARG001 — 路由占位段必须与路径模板同名，解析走完整 relative_path
    relative_path: str,
) -> FileResponse:
    """流式返回 .m2、.skin 或 .anim 原始字节，供前端解析器使用。"""
    source_path = _resolve_source_path(relative_path, suffixes=STREAM_SUFFIXES)
    if not source_path.is_file():
        raise HTTPException(status_code=404, detail=f"文件不存在：{relative_path}")

    return FileResponse(source_path, media_type="application/octet-stream")
