"""发布流水线的模块 SQL 生成：逐任务生成（或比对）并汇总文件 / 审计条目 / 统计。"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from app.core.path_display import project_rel
from app.patches.context import JobContext

from ._sql import generate_sql

_WRITTEN_STATUSES = ("written", "tombstone")


def generate_module_sql(
    contexts: list[JobContext], *, dry_run: bool
) -> tuple[list[Path], list[dict[str, Any]], dict[str, Any]]:
    """生成（或比对）模块 SQL；返回 (文件列表, 审计条目, 汇总)。"""
    files: list[Path] = []
    entries: list[dict[str, Any]] = []
    file_results: list[dict[str, str]] = []
    counts: Counter[str] = Counter()
    for ctx in contexts:
        result = generate_sql(ctx, output="module", dry_run=dry_run)
        job_files: list[dict[str, str]] = []
        for item in result.results:
            files.append(item.path)
            entry = {"job_id": ctx.job_id, "path": project_rel(item.path), "status": item.status}
            job_files.append(entry)
            file_results.append(entry)
            counts[item.status] += 1
        wrote = any(item["status"] in _WRITTEN_STATUSES for item in job_files)
        entries.append(
            {
                "job_id": ctx.job_id,
                "output": "module",
                "status": "written" if wrote else "unchanged",
                "files": job_files,
                "tables": ctx.sql_plan.model_dump()["tables"],
            }
        )
    return files, entries, {"counts": dict(counts), "files": file_results}
