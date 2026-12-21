"""校验报告输出、dry-run 计划落盘与任务状态回写。"""

from __future__ import annotations

import shutil
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.core import paths
from app.core.config import settings
from app.core.json_io import save_json
from app.core.path_display import project_rel
from app.core.paths import wow_dbc_dir
from app.patches import store, workspace_cleaner
from app.patches.build_log import log
from app.patches.constants import SQL_TYPE_LABELS
from app.patches.context import JobContext, write_yaml

from ._checks import JobValidation
from ._validation import validate_job


def write_validation_report(
    contexts: list[JobContext],
    job_assets: dict[str, list[Path]],
    timestamp: str,
    dry_run: bool = False,
) -> Path:
    """生成并写入校验报告。"""
    report_dir = paths.reports_dir() / timestamp
    report_path = report_dir / "validation-report.json"
    if dry_run:
        return report_path

    report_dir.mkdir(parents=True, exist_ok=True)
    results: list[JobValidation] = []
    for ctx in contexts:
        assets = job_assets.get(ctx.job_id, [])
        results.append(validate_job(ctx, assets))

    data = {
        "generated_at": datetime.now(UTC).isoformat(),
        "batch_size": len(contexts),
        "job_ids": [ctx.job_id for ctx in contexts],
        "all_passed": all(r.passed for r in results),
        "jobs": [
            {
                "job_id": r.job_id,
                "mount_name": r.mount_name,
                "passed": r.passed,
                "checks": [
                    {
                        "name": c.name,
                        "passed": c.passed,
                        "severity": c.severity,
                        "expected": c.expected,
                        "actual": c.actual,
                        "message": c.message,
                    }
                    for c in r.checks
                ],
            }
            for r in results
        ],
    }
    save_json(report_path, data)
    return report_path


def dump_plans(contexts: list[JobContext]) -> None:
    """把现场构建的计划写入各任务的 plans/ 目录，供 dry-run 审查。"""
    for ctx in contexts:
        plans_dir = ctx.job_dir / "plans"
        plans_dir.mkdir(parents=True, exist_ok=True)
        write_yaml(
            plans_dir / "dbc-plan.yaml",
            ctx.dbc_plan.model_dump(exclude_none=False),
        )
        write_yaml(
            plans_dir / "sql-plan.yaml",
            ctx.sql_plan.model_dump(exclude_none=False),
        )
        save_json(plans_dir / "assets.json", ctx.assets)


def clear_plans(contexts: list[JobContext]) -> None:
    """清理任务目录中遗留的 plans/（正式 build 前调用）。"""
    for ctx in contexts:
        shutil.rmtree(ctx.job_dir / "plans", ignore_errors=True)


@dataclass(frozen=True)
class BatchArtifacts:
    """一次构建落盘的批次产物路径（任务状态回写与结果汇总共用）。

    Attributes:
        mpq_path: 批次 MPQ 文件。
        report_path: 校验报告 validation-report.json。
        audit_path: 审计报告 audit-report.json。
    """

    mpq_path: Path
    report_path: Path
    audit_path: Path

    @property
    def batch(self) -> str:
        """批次时间戳目录名（YYYYMMDD_HHMMSS）。"""
        return self.mpq_path.parent.name


def _contexts_summary(contexts: list[JobContext]) -> str:
    """任务摘要按资源类型计数，不把宠物 job 写成坐骑。"""
    counts = Counter(ctx.resource.resource_type for ctx in contexts)
    if len(counts) == 1:
        kind, count = next(iter(counts.items()))
        return f"处理 {count} 个{SQL_TYPE_LABELS.get(kind, kind)}"
    detail = "、".join(
        f"{SQL_TYPE_LABELS.get(kind, kind)} {count}" for kind, count in sorted(counts.items())
    )
    return f"处理 {len(contexts)} 个资源（{detail}）"


def update_job_records(
    contexts: list[JobContext],
    sql_files: list[Path],
    artifacts: BatchArtifacts,
    dry_run: bool = False,
) -> None:
    """更新各任务 job.json 为 generated 状态。"""
    now = datetime.now(UTC).isoformat()
    relative_sql_files = [project_rel(f) for f in sql_files]
    summary = _contexts_summary(contexts)
    for ctx in contexts:
        manifest = ctx.manifest
        manifest["status"] = "generated"
        manifest["updated_at"] = now
        manifest["completed_at"] = now
        manifest["summary"] = summary
        artifacts_out = manifest.get("artifacts") or {}
        artifacts_out["output"] = {
            "dbc_dir": project_rel(wow_dbc_dir()),
            "sql_files": relative_sql_files,
            "mpq": project_rel(artifacts.mpq_path),
            "validation_report": project_rel(artifacts.report_path),
            "audit": project_rel(artifacts.audit_path),
        }
        manifest["artifacts"] = artifacts_out
        if not dry_run:
            store.write_job(ctx.job_dir, manifest)


def prune_old_builds(current_batch: str) -> None:
    """构建收尾自动修剪旧的未发布批次（保留 settings.patch_keep_builds 个）。

    修剪失败不改变构建结果——产物已经完整落盘。
    """
    if settings.patch_keep_builds <= 0:
        return
    try:
        workspace_cleaner.prune_build_batches(settings.patch_keep_builds, current_batch, log=log)
    except Exception as exc:
        log(f"[警告] 自动修剪旧构建批次失败：{exc}")
