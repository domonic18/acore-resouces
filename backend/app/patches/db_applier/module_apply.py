"""模块 SQL 导入：对照线上 ``updates`` 账本判定状态并经导入脚本入库。"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings
from app.patches.db_applier.errors import DbApplyError
from app.patches.db_applier.mysql import fetch_applied_updates, import_sql_file, record_applied

logger = logging.getLogger(__name__)

STATUS_APPLIED = "applied"
STATUS_CHANGED = "changed"
STATUS_PENDING = "pending"


@dataclass(frozen=True)
class SqlFileState:
    """单个 SQL 文件的导入状态。

    Attributes:
        path: 仓库内文件路径。
        name: 文件名（``updates`` 账本的主键）。
        content_hash: 当前文件内容的 SHA1（大写十六进制）。
        applied_hash: 线上账本记录的哈希；None 表示从未导入。
    """

    path: Path
    name: str
    content_hash: str
    applied_hash: str | None

    @property
    def status(self) -> str:
        """文件相对线上数据库的状态。"""
        if self.applied_hash is None:
            return STATUS_PENDING
        if self.applied_hash.upper() == self.content_hash.upper():
            return STATUS_APPLIED
        return STATUS_CHANGED

    @property
    def is_applied(self) -> bool:
        """是否已是最新（无需导入）。"""
        return self.status == STATUS_APPLIED

    @property
    def needs_import(self) -> bool:
        """是否需要导入（从未导入或内容有改动）。"""
        return self.status in (STATUS_PENDING, STATUS_CHANGED)


@dataclass
class DbApplyReport:
    """导入结果汇总。"""

    states: list[SqlFileState] = field(default_factory=list)
    imported: list[SqlFileState] = field(default_factory=list)
    failed: list[tuple[SqlFileState, str]] = field(default_factory=list)

    @property
    def pending(self) -> list[SqlFileState]:
        """从未导入过的文件。"""
        return [state for state in self.states if state.status == STATUS_PENDING]

    @property
    def changed(self) -> list[SqlFileState]:
        """内容有改动的文件。"""
        return [state for state in self.states if state.status == STATUS_CHANGED]

    @property
    def applied(self) -> list[SqlFileState]:
        """已是最新、无需导入的文件。"""
        return [state for state in self.states if state.status == STATUS_APPLIED]


def collect_sql_files(mount_id: int | None = None) -> list[Path]:
    """收集坐骑 SQL 文件。

    Args:
        mount_id: 只收集该坐骑 ID 的文件；None 表示全部。

    Returns:
        按文件名排序的 SQL 文件路径列表。
    """
    directory = settings.sql_mounts_dir
    if not directory.is_dir():
        return []
    files = sorted(
        (path for path in directory.rglob("*.sql") if path.is_file()), key=lambda p: p.name
    )
    if mount_id is not None:
        prefix = f"{mount_id:04d}"
        files = [path for path in files if path.name.startswith(prefix)]
    return files


def file_hash(path: Path) -> str:
    """计算 SQL 文件内容的 SHA1。

    Args:
        path: SQL 文件路径。

    Returns:
        大写十六进制哈希，与 AzerothCore ``updates.hash`` 的格式一致。
    """
    return hashlib.sha1(path.read_bytes()).hexdigest().upper()


def classify_files(files: list[Path], applied: dict[str, str]) -> list[SqlFileState]:
    """判定每个 SQL 文件相对线上数据库的状态。

    Args:
        files: SQL 文件路径列表。
        applied: {文件名: 记录哈希}。

    Returns:
        每个文件的状态。
    """
    return [
        SqlFileState(
            path=path,
            name=path.name,
            content_hash=file_hash(path),
            applied_hash=applied.get(path.name),
        )
        for path in files
    ]


def apply_sql_files(
    files: list[Path],
    *,
    include_changed: bool = False,
    dry_run: bool = False,
    progress: Callable[[str], None] | None = None,
) -> DbApplyReport:
    """把待导入的坐骑 SQL 导入线上 world 库。

    Args:
        files: 候选 SQL 文件路径列表。
        include_changed: 是否连同「内容有改动」的文件一起重新导入。
        dry_run: 只统计不导入。
        progress: 可选的进度回调。

    Returns:
        导入结果汇总。
    """
    states = classify_files(files, fetch_applied_updates())
    report = DbApplyReport(states=states)

    targets = [
        state
        for state in states
        if state.status == STATUS_PENDING or (include_changed and state.status == STATUS_CHANGED)
    ]
    if dry_run:
        return report

    for state in targets:
        if progress is not None:
            progress(f"导入 {state.name} …")
        try:
            import_sql_file(state.path)
        except DbApplyError as exc:
            logger.exception("导入 %s 失败", state.name)
            report.failed.append((state, str(exc)))
            continue
        record_applied(state.name, state.content_hash)
        report.imported.append(state)

    return report
