"""文件系统目录树 API 路由与资源目录（sources）删除 / 重命名入口。"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from app.api.deps import require_admin
from app.auth.security import AuthUser
from app.core.config import settings
from app.resources import source_files
from app.resources.source_file_errors import (
    SourceFileConflictError,
    SourceFileError,
    SourceFileForbiddenError,
    SourceFileNameInvalidError,
    SourceFileNotFoundError,
)
from app.schemas.files import (
    FileDeleteRequest,
    FileDeleteResultOut,
    FileImpactOut,
    FileRenameRequest,
    FileRenameResultOut,
    FileTreeNodeOut,
)

router = APIRouter(prefix="/api/files", tags=["files"])

# sources 文件服务的领域异常 → HTTP 状态码（本模块沿用 HTTPException 风格，不走 AppError 映射）
_SOURCE_FILE_STATUS: dict[type[SourceFileError], int] = {
    SourceFileNotFoundError: 404,
    SourceFileForbiddenError: 403,
    SourceFileNameInvalidError: 400,
    SourceFileConflictError: 409,
}
_T = TypeVar("_T")


def _allowed_roots() -> dict[str, Path]:
    """允许浏览的根目录；调用时才读 settings，测试重定向目录后立即生效。"""
    return {"sources": settings.sources_dir, "resources": settings.resources_dir}


_DEFAULT_MAX_CHILDREN = 500

# 管理员下载项目内产物（补丁任务 SQL / 报告 / manifest、MPQ 提取缓存、模块 SQL 等）
# 时允许的顶层目录；凭据文件与 SQLite 库即使在允许目录内也不给。
_ARTIFACT_ROOTS = ("workspace", "data", "sources", "docs")
_ARTIFACT_DENIED_SUFFIXES = (".db", ".db-wal", ".db-shm", ".db-journal", ".sqlite", ".sqlite3")


def _safe_iterdir(path: Path) -> list[Path]:
    """安全读取目录内容，跳过符号链接并容错权限错误。"""
    try:
        entries = [e for e in path.iterdir() if not e.is_symlink()]
    except OSError:
        return []
    return sorted(entries, key=lambda p: (not p.is_dir(), p.name.lower()))


def _build_tree(
    path: Path,
    relative_prefix: str,
    max_depth: int,
    current_depth: int = 0,
    max_children: int = _DEFAULT_MAX_CHILDREN,
) -> dict[str, Any] | None:
    """递归构建目录树字典，支持深度限制与子项数上限。

    ``children`` 仅在未达深度上限时出现，``truncated`` 仅在子项被截断时出现
    （路由以 ``exclude_unset`` 序列化，缺省键即不输出）。

    Args:
        path: 当前文件或目录路径。
        relative_prefix: 用于返回的相对路径前缀。
        max_depth: 最大递归深度；0 表示仅当前节点。
        current_depth: 当前深度。
        max_children: 每个目录最多返回的子项数量。

    Returns:
        目录树节点字典，若路径不存在则返回 None。
    """
    if not path.exists():
        return None

    name = path.name or relative_prefix

    if path.is_dir():
        if current_depth < max_depth:
            entries = _safe_iterdir(path)
            truncated = False
            if len(entries) > max_children:
                entries = entries[:max_children]
                truncated = True
            children: list[dict[str, Any]] = []
            for entry in entries:
                child_prefix = f"{relative_prefix}/{entry.name}" if relative_prefix else entry.name
                child = _build_tree(
                    entry,
                    child_prefix,
                    max_depth,
                    current_depth + 1,
                    max_children,
                )
                if child is not None:
                    children.append(child)
            node: dict[str, Any] = {
                "name": name,
                "path": relative_prefix,
                "type": "directory",
                "children": children,
            }
            if truncated:
                node["truncated"] = True
            return node
        return {"name": name, "path": relative_prefix, "type": "directory"}

    return {"name": name, "path": relative_prefix, "type": "file"}


def _resolve_tree_path(root: str, relative_path: str) -> Path:
    """校验并解析允许根目录下的相对路径。

    Args:
        root: 根目录标识，必须是 _allowed_roots() 的键。
        relative_path: 相对 root 的路径。

    Returns:
        校验通过的绝对目录路径。

    Raises:
        HTTPException: 根目录无效、路径越界、目标不是目录时抛出。
    """
    roots = _allowed_roots()
    if root not in roots:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的根目录：{root}。允许的值为：{', '.join(roots)}",
        )

    base = roots[root].resolve()
    target = (base / relative_path).resolve()

    try:
        target.relative_to(base)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="非法路径") from exc

    if not target.is_dir():
        raise HTTPException(status_code=404, detail=f"目录不存在：{relative_path}")

    return target


@router.get("/tree", response_model=FileTreeNodeOut, response_model_exclude_unset=True)
def get_file_tree(
    root: str = Query("sources", description="根目录：sources 或 resources"),
    depth: int = Query(2, ge=1, le=5, description="递归深度"),
) -> FileTreeNodeOut:
    """获取指定根目录的文件夹树结构。"""
    roots = _allowed_roots()
    if root not in roots:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的根目录：{root}。允许的值为：{', '.join(roots)}",
        )

    base_path = roots[root]
    tree = _build_tree(base_path, root, depth)
    if tree is None:
        raise HTTPException(status_code=404, detail=f"根目录不存在：{root}")

    return FileTreeNodeOut.model_validate(tree)


@router.get("/tree/{root}", response_model=FileTreeNodeOut, response_model_exclude_unset=True)
def get_file_subtree(
    root: str,
    path: str = Query("", description="相对 root 的路径，如 mounts/foo"),
    depth: int = Query(1, ge=1, le=3, description="递归深度"),
) -> FileTreeNodeOut:
    """获取指定路径下的文件夹树结构，用于懒加载深层目录。"""
    target = _resolve_tree_path(root, path)
    prefix = f"{root}/{path}" if path else root
    tree = _build_tree(target, prefix, depth)
    if tree is None:
        raise HTTPException(status_code=404, detail=f"路径不存在：{path}")

    return FileTreeNodeOut.model_validate(tree)


def _require_sources_root(root: str) -> None:
    """删除 / 重命名只对资源目录（sources）开放；数据目录（resources）只读。"""
    roots = _allowed_roots()
    if root not in roots:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的根目录：{root}。允许的值为：{', '.join(roots)}",
        )
    if root != "sources":
        raise HTTPException(
            status_code=400, detail="数据目录只读，删除 / 重命名仅支持资源目录（sources）"
        )


def _call_source_file(action: Callable[[], _T]) -> _T:
    """执行 sources 文件服务并把领域异常转成带状态码的 HTTPException。"""
    try:
        return action()
    except SourceFileError as exc:
        raise HTTPException(status_code=_SOURCE_FILE_STATUS[type(exc)], detail=str(exc)) from exc


@router.get("/{root}/impact", response_model=FileImpactOut)
def get_file_impact(
    root: str,
    path: str = Query(..., min_length=1, description="相对 root 的路径，如 mounts/deer"),
) -> FileImpactOut:
    """删除 / 重命名前的影响：引用该路径的资源清单与两条规则的允许态。"""
    _require_sources_root(root)
    return _call_source_file(lambda: source_files.inspect(path))


@router.post("/{root}/rename", response_model=FileRenameResultOut)
def rename_file_entry(
    root: str, body: FileRenameRequest, _admin: AuthUser = Depends(require_admin)
) -> FileRenameResultOut:
    """重命名目录 / 文件并同步改写引用它的 YAML；改写失败的资源在 ``failed`` 中返回。"""
    _require_sources_root(root)
    return _call_source_file(lambda: source_files.rename(body.path, body.new_name))


@router.post("/{root}/delete", response_model=FileDeleteResultOut)
def delete_file_entry(
    root: str, body: FileDeleteRequest, _admin: AuthUser = Depends(require_admin)
) -> FileDeleteResultOut:
    """把目录 / 文件移入回收站 workspace/trash/{时间戳}/；被资源引用时须 ``acknowledge``。"""
    _require_sources_root(root)
    return _call_source_file(lambda: source_files.delete(body.path, acknowledge=body.acknowledge))


def _resolve_artifact_path(path: str) -> Path:
    """校验项目根相对的产物路径是否在可下载范围内。

    只做词法归一、不跟随软链接：模块 SQL 目录是指向 AzerothCore 仓库的软链接，
    按真实路径校验会落到项目根之外。

    Raises:
        HTTPException: 路径越界（403）、不在允许的顶层目录（403）、凭据或
            数据库文件（403）。
    """
    root = settings.project_root
    target = Path(os.path.normpath(root / path))
    try:
        relative = target.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="非法路径") from exc
    parts = relative.parts
    if not parts or parts[0] not in _ARTIFACT_ROOTS:
        raise HTTPException(status_code=403, detail="该路径不在可下载范围内")
    name = target.name.lower()
    if any(part.startswith(".env") for part in parts) or name.endswith(_ARTIFACT_DENIED_SUFFIXES):
        raise HTTPException(status_code=403, detail="该文件不允许下载")
    return target


@router.get("/artifact/{path:path}")
def download_artifact(path: str) -> FileResponse:
    """下载项目内产物文件（仅管理员：中间件对 viewer 拒绝 /api/files 前缀）。"""
    target = _resolve_artifact_path(path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"文件不存在：{path}")
    return FileResponse(target)
