"""sources 目录的删除 / 重命名服务（资源目录页右键操作）。

删除 = 移入回收站 ``workspace/trash/{时间戳}/{原相对路径}``，不动 YAML；
重命名按目标类型规则（``source_file_rules``）决定能否改名，改名后同步改写 YAML 引用
（目录 → model_folder，.m2 大小写 → model_name 文件名段，.blp → texture_variation_N）。
YAML 改写逐资源 try/except，失败进 ``failed`` 列表且不回滚磁盘改名（改名本身已成功）。
"""

from __future__ import annotations

import logging
import re
import shutil
from datetime import datetime
from pathlib import Path, PurePosixPath

from app.core import paths
from app.core.config import settings
from app.resources.repository import iter_entries
from app.resources.source_file_errors import (
    SourceFileConflictError,
    SourceFileForbiddenError,
    SourceFileNameInvalidError,
    SourceFileNotFoundError,
)
from app.resources.source_file_rules import PlannedUpdate, plan_updates, rules_for
from app.resources.source_refs import fold_path, index_source_refs
from app.resources.store import save_resource
from app.schemas.files import (
    FileDeleteResultOut,
    FileImpactOut,
    FileRefOut,
    FileRenameResultOut,
    FileUpdateFailureOut,
)

logger = logging.getLogger(__name__)

_INVALID_NAME_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')
_WINDOWS_RESERVED = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
_MAX_NAME_BYTES = 255


def _is_case_only(old_name: str, new_name: str) -> bool:
    return fold_path(old_name) == fold_path(new_name)


def _resolve(rel: str) -> Path:
    """把 sources 相对路径解析为绝对路径：拒绝符号链接与 ``..``，越界即 Forbidden。"""
    parts = PurePosixPath(rel).parts
    if not parts or any(p in ("", ".", "..") for p in parts):
        raise SourceFileForbiddenError("非法路径")
    base = settings.sources_dir.resolve()
    target = base
    for part in parts:
        target = target / part
        if target.is_symlink():
            raise SourceFileForbiddenError("不允许操作符号链接")
    resolved = target.resolve()
    try:
        resolved.relative_to(base)
    except ValueError as exc:
        raise SourceFileForbiddenError("非法路径") from exc
    if not resolved.exists():
        raise SourceFileNotFoundError(f"路径不存在：{rel}")
    return resolved


def _validate_name(name: str) -> None:
    """名称规则对齐 Windows 客户端：MPQ 内路径最终落到玩家机器上。"""
    reason: str | None = None
    if not name:
        reason = "名称不能为空"
    elif name != name.strip():
        reason = "名称首尾不能有空白"
    elif name in (".", "..") or _INVALID_NAME_CHARS.search(name):
        reason = '名称不能包含 / \\ : * ? " < > | 或控制字符'
    elif name.endswith("."):
        reason = "名称不能以句点结尾"
    elif len(name.encode("utf-8")) > _MAX_NAME_BYTES:
        reason = f"名称超过 {_MAX_NAME_BYTES} 字节"
    elif name.split(".", 1)[0].upper() in _WINDOWS_RESERVED:
        reason = f"{name} 是 Windows 保留名"
    if reason:
        raise SourceFileNameInvalidError(f"无效名称：{reason}")


def _same_file(source: Path, dest: Path) -> bool:
    try:
        return source.samefile(dest)
    except OSError:
        return False


def inspect(rel: str) -> FileImpactOut:
    """返回目标的引用清单与重命名 / 删除两条规则的允许态。"""
    target = _resolve(rel)
    index = index_source_refs()
    rules = rules_for(index, rel, target)
    return FileImpactOut(
        path=rel,
        name=target.name,
        type="directory" if target.is_dir() else "file",
        references=[ref.out() for ref in index.inside(rel)],
        rename_allowed=rules.rename_allowed,
        rename_block_reason=rules.rename_block_reason,
        delete_allowed=rules.delete_allowed,
        delete_block_reason=rules.delete_block_reason,
    )


def _apply_updates(
    planned: list[PlannedUpdate],
) -> tuple[list[FileRefOut], list[FileUpdateFailureOut]]:
    """逐资源改写 YAML；单个失败只记录不回滚（磁盘改名已成功，由前端提示手工处理）。"""
    updated: list[FileRefOut] = []
    failed: list[FileUpdateFailureOut] = []
    for item in planned:
        original = item.ref.resource
        old_paths = [p for p, r in iter_entries(original.resource_type) if r.id == original.id]
        try:
            item.apply()
            validated = type(item.resource).model_validate(item.resource.model_dump(by_alias=True))
            save_resource(validated, retire=old_paths)
            updated.append(item.ref.out())
        except Exception:
            logger.exception(
                "目录改名后改写资源 YAML 失败：%s #%s", original.resource_type, original.id
            )
            failed.append(
                FileUpdateFailureOut(
                    resource_type=original.resource_type,
                    resource_id=original.id,
                    error="写入 YAML 失败，详见服务日志",
                )
            )
    return updated, failed


def rename(rel: str, new_name: str) -> FileRenameResultOut:
    """重命名 sources 下的目录 / 文件，并同步改写引用它的 YAML。

    Raises:
        SourceFileNameInvalidError: 名称不合法或改变了扩展名。
        SourceFileConflictError: 目标类型不允许重命名、目标已存在、词干被锁定。
    """
    _validate_name(new_name)
    target = _resolve(rel)
    index = index_source_refs()
    rules = rules_for(index, rel, target)
    if not rules.rename_allowed:
        raise SourceFileConflictError("blocked", rules.rename_block_reason or "该目标不允许重命名")
    case_only = _is_case_only(target.name, new_name)
    new_suffix = fold_path(PurePosixPath(new_name).suffix)
    if not target.is_dir() and fold_path(target.suffix) != new_suffix:
        raise SourceFileNameInvalidError("重命名不能改变扩展名")
    dest = target.with_name(new_name)
    if (dest.exists() or dest.is_symlink()) and not _same_file(target, dest):
        raise SourceFileConflictError("exists", f"目标已存在：{new_name}")
    planned = plan_updates(index, rel, target, new_name, case_only)
    target.rename(dest)
    updated, failed = _apply_updates(planned)
    return FileRenameResultOut(
        old_path=rel,
        new_path=str(PurePosixPath(rel).with_name(new_name)),
        updated=updated,
        failed=failed,
    )


def delete(rel: str, *, acknowledge: bool = False) -> FileDeleteResultOut:
    """把目标移入回收站 ``workspace/trash/{时间戳}/{原相对路径}``；有引用时须显式确认。

    Raises:
        SourceFileConflictError: 目标类型不允许删除、被引用但未确认、回收站已有同名路径。
    """
    target = _resolve(rel)
    index = index_source_refs()
    rules = rules_for(index, rel, target)
    if not rules.delete_allowed:
        raise SourceFileConflictError("blocked", rules.delete_block_reason or "该目标不允许删除")
    refs = index.inside(rel)
    if refs and not acknowledge:
        raise SourceFileConflictError(
            "has_references", f"该目标被 {len(refs)} 处资源引用，请确认后重试"
        )
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = paths.trash_dir() / stamp / PurePosixPath(rel)
    if dest.exists():
        raise SourceFileConflictError("exists", f"回收站已存在同名路径：{dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(target), str(dest))
    return FileDeleteResultOut(
        path=rel, trash_path=dest.relative_to(settings.workspace_dir).as_posix()
    )
