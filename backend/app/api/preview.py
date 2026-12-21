"""预览服务 REST API 路由。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from app.core.config import settings
from app.preview.asset_resolver import resolve_resource_dir
from app.preview.icon_index import find_icon_path, refresh_icon_index
from app.preview.m2_reader import m2_metadata_to_dict, read_m2_metadata
from app.preview.thumbnail_cache import get_or_create_thumbnail
from app.schemas.preview import M2MetadataOut, ModelPreviewOut, PreviewResourceType

router = APIRouter(prefix="/api/preview", tags=["preview"])
logger = logging.getLogger(__name__)

# 预览路由对任一有资源查看权限的账号开放，可读取的范围只限原始资源与运行时
# 图片缓存（缩略图 / MPQ 提取缓存）。补丁产物、报告、账号库等走管理员的
# /api/files/artifact；根目录绝不能用 project_root——容器里它是 /。
STREAM_SUFFIXES = frozenset({".m2", ".skin", ".anim"})
IMAGE_SUFFIXES = frozenset({".blp", ".png", ".gif", ".jpg", ".jpeg", ".webp"})
RESOURCE_TYPES: tuple[PreviewResourceType, ...] = ("mount", "pet", "npc", "costume")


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
) -> FileResponse:
    """预览 .blp 贴图文件，支持生成指定尺寸的 WebP 缩略图。"""
    source_path = _resolve_source_path(path, suffixes=frozenset({".blp"}))
    if not source_path.exists():
        raise HTTPException(status_code=404, detail=f"文件不存在：{path}")

    try:
        if size is None:
            # 原图输出为 WebP
            cache_path = get_or_create_thumbnail(source_path, size=(4096, 4096), quality=95)
        else:
            cache_path = get_or_create_thumbnail(source_path, size=(size, size))
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=f"无法解码 BLP：{exc}") from exc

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


def _list_files_by_extensions(
    directory: Path,
    extensions: set[str],
) -> list[Path]:
    """大小写不敏感地收集指定扩展名的文件。"""
    ext_lower = {ext.lower() for ext in extensions}
    return sorted(p for p in directory.rglob("*") if p.is_file() and p.suffix.lower() in ext_lower)


@router.get(
    "/model/{model_folder:path}", response_model=ModelPreviewOut, response_model_exclude_unset=True
)
def preview_model(
    model_folder: str,
    resource_type: str | None = Query(None, description="资源类型：mount/pet/npc/costume"),
) -> ModelPreviewOut:
    """获取 M2 模型元数据、贴图列表与 skin 文件列表，用于前端原生 M2 渲染。"""
    if resource_type is None:
        # 依次尝试 mounts/pets/npcs/costumes 定位 model_folder
        for candidate in RESOURCE_TYPES:
            resource_dir = resolve_resource_dir(candidate, model_folder)
            m2_files = _list_files_by_extensions(resource_dir, {".m2"})
            if m2_files:
                resource_type = candidate
                break

    if resource_type is None:
        raise HTTPException(status_code=404, detail=f"未找到模型目录：{model_folder}")

    if resource_type not in RESOURCE_TYPES:
        raise HTTPException(status_code=400, detail=f"不支持的资源类型：{resource_type}")

    resource_dir = resolve_resource_dir(resource_type, model_folder)
    if not resource_dir.resolve().is_relative_to(settings.sources_dir.resolve()):
        raise HTTPException(status_code=403, detail="非法路径")
    if not resource_dir.exists():
        raise HTTPException(status_code=404, detail=f"模型目录不存在：{model_folder}")

    m2_files = _list_files_by_extensions(resource_dir, {".m2"})
    if not m2_files:
        return ModelPreviewOut(
            model_folder=model_folder,
            resource_type=resource_type,
            status="not_found",
            m2_files=[],
            skin_files=[],
            blp_files=[],
            anim_files=[],
            metadata=None,
            message="未找到 .m2 文件",
        )

    # 优先选择主视图 .m2（排除 _lod、_saddle 等变体）
    main_m2 = min(
        (m2 for m2 in m2_files if all(s not in m2.stem.lower() for s in ("_lod", "_saddle"))),
        key=lambda p: len(p.name),
        default=min(m2_files, key=lambda p: len(p.name)),
    )

    skin_files = _list_files_by_extensions(resource_dir, {".skin"})
    blp_files = _list_files_by_extensions(resource_dir, {".blp"})
    anim_files = _list_files_by_extensions(resource_dir, {".anim"})

    try:
        metadata = read_m2_metadata(main_m2)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=f"无法解析 M2：{exc}") from exc

    status: Literal["available", "skin_missing"] = "available" if skin_files else "skin_missing"

    return ModelPreviewOut(
        model_folder=model_folder,
        resource_type=resource_type,
        status=status,
        m2_files=[str(p.relative_to(settings.project_root)) for p in m2_files],
        main_m2=str(main_m2.relative_to(settings.project_root)),
        skin_files=[str(p.relative_to(settings.project_root)) for p in skin_files],
        blp_files=[str(p.relative_to(settings.project_root)) for p in blp_files],
        anim_files=[str(p.relative_to(settings.project_root)) for p in anim_files],
        metadata=M2MetadataOut.model_validate(m2_metadata_to_dict(metadata)),
    )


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
