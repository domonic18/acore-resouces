"""调试任务 SQL 直连导入与回滚：不经导入脚本、不登记 ``updates`` 账本。"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.dbc.constants import CUSTOM_ITEM_MIN_ENTRY
from app.patches.constants import SqlTable
from app.patches.db_applier.errors import DbApplyError
from app.patches.db_applier.mysql import run_mysql, run_mysql_file
from app.patches.sql_parsing import (
    INSERT_RE,
    lootid_backfill_entries,
    render_lootid_restore,
    split_sql_values,
)
from app.patches.store import is_job_id

logger = logging.getLogger(__name__)

_DELETE_LINE_RE = re.compile(r"^(DELETE FROM [^\n]+;)[ \t]*$", re.MULTILINE)
_ADD_FILE_SUFFIX = "_add.sql"


@dataclass
class JobApplyReport:
    """调试任务 SQL 导入 / 回滚结果。

    ``files`` 为 (文件, 将执行或已执行的语句)：导入是整文件喂给 mysql，语句清单
    为空；回滚只跑 DELETE 与 lootid 回填的还原 UPDATE，清单即回滚内容（dry-run
    预览用）。
    """

    job_id: str
    revert: bool
    dry_run: bool
    files: list[tuple[Path, list[str]]]
    applied: list[Path] = field(default_factory=list)
    failed: list[tuple[Path, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """机读形式（CLI --json 输出）。"""
        return {
            "job_id": self.job_id,
            "action": "revert" if self.revert else "import",
            "dry_run": self.dry_run,
            "files": [
                {"path": str(path), "statements": statements} for path, statements in self.files
            ],
            "applied": [str(path) for path in self.applied],
            "failed": [{"path": str(path), "error": error} for path, error in self.failed],
        }


def extract_revert_statements(path: Path) -> list[str]:
    """提取回滚语句：逐行 DELETE（不跑 INSERT）+ lootid 回填对应的还原 UPDATE。"""
    text = path.read_text(encoding="utf-8")
    statements = _DELETE_LINE_RE.findall(text)
    statements.extend(render_lootid_restore(entry) for entry in lootid_backfill_entries(text))
    return statements


def collect_job_sql_files(job_id: str) -> list[Path]:
    """调试任务目录 ``patch-jobs/<job>/sql/`` 下的 SQL 文件（按文件名排序）。

    Raises:
        DbApplyError: 任务 ID 非法（同时防路径穿越）。
    """
    if not is_job_id(job_id):
        raise DbApplyError(f"非法任务 ID：{job_id!r}（形如 mount_0001）")
    sql_dir = settings.patch_jobs_dir / job_id / "sql"
    if not sql_dir.is_dir():
        return []
    return sorted((path for path in sql_dir.glob("*.sql") if path.is_file()), key=lambda p: p.name)


def _reused_official_items(path: Path) -> list[int]:
    """Add 文件里 INSERT 的官方物品 entry（低于自定义段 = 复用的官方物品）。"""
    entries: set[int] = set()
    for match in INSERT_RE.finditer(path.read_text(encoding="utf-8")):
        if match.group("table") != SqlTable.ITEM_TEMPLATE:
            continue
        columns = [c.strip().strip("`") for c in match.group("columns").split(",")]
        if "entry" not in columns:
            continue
        index = columns.index("entry")
        values = split_sql_values(match.group("values"))
        if index < len(values) and values[index].isdigit():
            entry = int(values[index])
            if entry < CUSTOM_ITEM_MIN_ENTRY:
                entries.add(entry)
    return sorted(entries)


def _revert_plan(job_id: str, files: list[Path]) -> list[tuple[Path, list[str]]]:
    """回滚计划：文件倒序、每个文件只取回滚语句（DELETE + lootid 还原）。

    add 文件复用了官方物品时整体拒绝（零写入）：官方行已被调试 SQL 的 INSERT
    覆盖，原值不在文件里，只跑 DELETE 会把官方物品删没，只能从备份恢复。
    """
    for path in files:
        if not path.name.endswith(_ADD_FILE_SUFFIX):
            continue
        official = _reused_official_items(path)
        if official:
            raise DbApplyError(
                f"回滚 {job_id} 被拒绝：add 文件复用了官方物品（item_template entry: "
                f"{', '.join(str(entry) for entry in official)}），官方行已被覆盖、"
                "原值不在文件里，只跑 DELETE 会把官方物品删没。请从备份恢复该行后手工处理。"
            )
    return [(path, extract_revert_statements(path)) for path in reversed(files)]


def _run_plan(report: JobApplyReport, *, revert: bool) -> None:
    """按计划执行：回滚跑回滚语句集，导入整文件喂 mysql；失败收集后继续。"""
    for path, statements in report.files:
        try:
            if statements:
                run_mysql("\n".join(statements))
            elif not revert:
                run_mysql_file(path)
        except DbApplyError as exc:
            logger.exception("%s %s 失败", "回滚" if revert else "导入", path.name)
            report.failed.append((path, str(exc)))
            continue
        report.applied.append(path)


def apply_job_sql(job_id: str, *, revert: bool = False, dry_run: bool = True) -> JobApplyReport:
    """把调试任务的 SQL 直连导入测试库；``revert=True`` 只跑回滚语句、文件倒序。

    Args:
        job_id: 任务 ID（形如 ``mount_0001``）。
        revert: True 为回滚：按文件倒序只执行各文件的 DELETE 与 lootid 还原语句。
        dry_run: 只列计划不执行。

    Returns:
        导入 / 回滚结果。

    Raises:
        DbApplyError: 任务 ID 非法，或回滚会删到复用的官方物品行。
    """
    files = collect_job_sql_files(job_id)
    plan = _revert_plan(job_id, files) if revert else [(path, []) for path in files]
    report = JobApplyReport(job_id=job_id, revert=revert, dry_run=dry_run, files=plan)
    if dry_run:
        return report
    _run_plan(report, revert=revert)
    return report
