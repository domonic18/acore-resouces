"""MPQ 单文件提取（按档案指纹缓存）与按扩展名的内容分发。"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

from app.core import paths
from app.core.path_display import display_path, project_rel_strict
from app.patches.mpq_inspector.archives import (
    MpqFileNotFoundError,
    check_proc,
    resolve_archive,
    run_mpqcli,
    validate_inner_path,
)

logger = logging.getLogger(__name__)

TEXT_PREVIEW_LIMIT = 512 * 1024
TEXT_SUFFIXES = {".txt", ".lua", ".toc", ".md", ".xml", ".csv", ".ini", ".json"}


def cache_dir(archive: Path) -> Path:
    """提取缓存目录：workspace/assets/mpq-cache/{hash}（档案重建即失效）。"""
    stat = archive.stat()
    rel = project_rel_strict(archive) or archive.name
    digest = hashlib.sha256(f"{rel}:{stat.st_mtime_ns}:{stat.st_size}".encode()).hexdigest()[:16]
    return paths.mpq_cache_dir() / digest


def extract_file(archive_rel: str, inner_path: str) -> Path:
    """提取单个文件到缓存目录（命中跳过 mpqcli），返回本地路径。

    Raises:
        MpqArchiveNotFoundError / MpqInvalidPathError: 参数问题。
        MpqFileNotFoundError: 路径不存在于档案中。
        MpqInspectionError: mpqcli 失败。
    """
    archive = resolve_archive(archive_rel)
    inner = validate_inner_path(inner_path)
    cache_root = cache_dir(archive)
    target = cache_root.joinpath(*inner.split("/"))
    if target.is_file() and target.stat().st_size > 0:
        return target

    cache_root.mkdir(parents=True, exist_ok=True)
    # StormLib 按反斜杠分隔符计算路径哈希，extract 需用档案内原生分隔符
    proc = run_mpqcli(
        ["extract", str(archive), "-f", inner.replace("/", "\\"), "-o", str(cache_root), "-k"]
    )
    check_proc(proc, f"{archive.name}:{inner}")
    if not target.is_file():
        raise MpqFileNotFoundError(f"路径不存在于档案中：{inner}")
    logger.info("MPQ 提取：%s → %s", inner, target)
    return target


def read_file_preview(archive_rel: str, inner_path: str) -> dict[str, Any]:
    """提取文件并按扩展名分发：text / blp / dbc / binary。

    blp / binary 的前端展示与下载经 /api/preview/blp|file + cache_path
    （project_root 相对路径）复用现有预览链路，此处不返回内容本体。
    """
    inner = validate_inner_path(inner_path)
    target = extract_file(archive_rel, inner)
    stat = target.stat()
    cache_rel = project_rel_strict(target)
    suffix = Path(inner).suffix.lower()

    result: dict[str, Any] = {
        "kind": "binary",
        "path": inner,
        "size": stat.st_size,
        "cache_path": cache_rel,
        # 提取件在测试临时目录（project_root 外）时为 None
        "cache_abs_path": display_path(target) if cache_rel else None,
    }
    if suffix in TEXT_SUFFIXES and stat.st_size <= TEXT_PREVIEW_LIMIT:
        data = target.read_bytes()
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError:
            content = data.decode("latin-1")
        result["kind"] = "text"
        result["content"] = content
    elif suffix == ".blp":
        result["kind"] = "blp"
    elif suffix == ".dbc":
        result["kind"] = "dbc"
    return result
