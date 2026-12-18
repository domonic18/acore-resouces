"""发布流水线（``patch build --release``）。

输入是 YAML 阵容（``lineup.derive_lineup``）而非任务列表：发布区三棵树
——wow-dbc 工作区、模块 ``mounts/`` SQL、批次 MPQ——重建为阵容的纯函数，
跑完一次 ``--release``，三处的 ``git status`` 差异就是本次发布的内容差异
（docs/arch/06 §四）。

实跑阶段：lineup → 预检收缩 → 建任务 → 冲突检查 → 写阵容 DBC 行（force）→
剪非阵容 DBC 行 → 模块目录分流 → 生成模块 SQL → 打 production MPQ →
校验报告 / changelog / 审计 → 回写任务状态 → release-report → 修剪旧构建。
dry-run 只算计划：不建任务、不写 DBC / SQL / 模块目录 / MPQ，只落
``workspace/reports/release-plan-<时间>.json``。
"""

from __future__ import annotations

import dataclasses
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core import paths
from app.core.config import settings
from app.core.json_io import save_json
from app.core.path_display import project_rel
from app.core.paths import sql_mounts_dir
from app.patches.audit_report import write_audit_report
from app.patches.build_log import log, phase, progress
from app.patches.context import JobContext, context_from_resource, ensure_sql_symlink
from app.patches.errors import DbcConflictError, ReleasePreflightError
from app.patches.exporter import create_patch_job
from app.patches.lineup import (
    LineupSnapshot,
    compute_lineup_shrink,
    derive_lineup,
    lineup_job_id,
    load_release_resources,
)
from app.resources import changelog
from app.schemas.resource import Resource

from ._dbc import apply_dbc_operations, check_conflicts, collect_dbc_operations
from ._mpq import MpqBuildRequest, build_mpq
from ._prune import (
    PRUNE_MIN_IDS,
    PrunePlan,
    apply_module_cleanup,
    apply_prune,
    compute_prune_plan,
    plan_module_cleanup,
    publisher_table_ids,
)
from ._reports import prune_old_builds, update_job_records, write_validation_report
from ._sql import generate_sql

_WRITTEN_STATUSES = ("written", "tombstone")


def _load_resources() -> list[Resource]:
    return load_release_resources()


def _guard_shrink(lineup_ids: frozenset[str], accept: bool) -> list[str]:
    """现役补丁含非阵容 job 时中止，除非调用方已确认阵容收缩。"""
    shrink = compute_lineup_shrink(lineup_ids)
    if not shrink:
        return []
    if not accept:
        raise ReleasePreflightError(
            "现役补丁含有不在发布阵容的任务，预检未通过（尚未改动任何文件）："
            f"{', '.join(shrink)}。核对 YAML 状态无误后加 --accept-lineup-shrink 放行。",
            shrink=shrink,
        )
    log(f"阵容收缩 {len(shrink)} 只（已确认放行）：{', '.join(shrink)}")
    return shrink


def _log_lineup(snapshot: LineupSnapshot, total: int) -> None:
    log(f"发布阵容 {len(snapshot.resources)} 只（YAML 共 {total} 只）。")
    by_stage = Counter(item.stage for item in snapshot.excluded)
    if by_stage:
        log(
            "不在阵容："
            + "、".join(f"{stage} {count}" for stage, count in sorted(by_stage.items()))
        )


def _collect_and_check(
    contexts: list[JobContext],
) -> dict[str, list[tuple[JobContext, dict[str, Any]]]]:
    grouped = collect_dbc_operations(contexts)
    conflicts = check_conflicts(grouped)
    if conflicts:
        details = "; ".join(
            f"{job_id}: " + ", ".join(f"{dbc}#{rid}" for dbc, rid in items)
            for job_id, items in conflicts.items()
        )
        raise DbcConflictError(
            f"存在 DBC ID 冲突，停止发布构建：{details}", job_ids=sorted(conflicts)
        )
    return grouped


def _plan_contexts(lineup: list[Resource]) -> list[JobContext]:
    """只读：按阵容现场构建计划，不建任务目录。"""
    contexts: list[JobContext] = []
    progress(0, len(lineup), None)
    for index, resource in enumerate(lineup, start=1):
        progress(index, len(lineup), lineup_job_id(resource))
        contexts.append(
            context_from_resource(resource, settings.patch_jobs_dir / lineup_job_id(resource))
        )
    return contexts


def _build_contexts(lineup: list[Resource]) -> list[JobContext]:
    """逐只创建/刷新任务（幂等，保留既有状态与产物登记）后现场构建计划。"""
    contexts: list[JobContext] = []
    progress(0, len(lineup), None)
    for index, resource in enumerate(lineup, start=1):
        job_id = lineup_job_id(resource)
        progress(index, len(lineup), job_id)
        create_patch_job(resource.resource_type, resource.id)
        contexts.append(context_from_resource(resource, settings.patch_jobs_dir / job_id))
    return contexts


def _generate_module_sql(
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


def _plan_only(
    snapshot: LineupSnapshot, non_lineup: list[Resource], shrink: list[str], obfuscation: str
) -> dict[str, Any]:
    phase("plan")
    log("试运行：只算计划，不建任务、不改 DBC / SQL / 模块目录 / MPQ。")
    lineup = list(snapshot.resources)
    contexts = _plan_contexts(lineup)
    _collect_and_check(contexts)

    log("计算 DBC 修剪计划...")
    prune_plan = compute_prune_plan(
        lineup, non_lineup, publisher=publisher_table_ids(PRUNE_MIN_IDS)
    )
    for name, table in prune_plan.tables.items():
        log(
            f"  {name}: 将删 {len(table.delete_ids)} 行，官方段保护 "
            f"{len(table.protected_ids)}，源表缺失 {len(table.missing_ids)}，"
            f"发行方保护 {len(table.publisher_ids)}"
        )

    log("计算模块目录清理计划...")
    cleanup_plan = plan_module_cleanup(sql_mounts_dir(), lineup, lineup + non_lineup)
    action = "move" if cleanup_plan.first_run else "remove"
    log(
        f"  将 {action} {len(cleanup_plan.delete_dirs)} 个目录，"
        f"保留 {len(cleanup_plan.keep_dirs)} 个（首跑：{cleanup_plan.first_run}）"
    )

    log("比对模块 SQL...")
    _, sql_entries, sql_summary = _generate_module_sql(contexts, dry_run=True)
    log(f"  {sql_summary['counts']}")

    job_ids = [lineup_job_id(resource) for resource in lineup]
    plan = {
        "generated_at": datetime.now(UTC).isoformat(),
        "dry_run": True,
        "mode": "production",
        "obfuscation": obfuscation,
        "lineup": {"count": len(lineup), "job_ids": job_ids},
        "excluded": [dataclasses.asdict(item) for item in snapshot.excluded],
        "lineup_shrink": shrink,
        "dbc_prune": prune_plan.to_dict(),
        "module_cleanup": {**cleanup_plan.to_dict(), "action": action},
        "sql": {**sql_summary, "jobs": sql_entries},
    }
    plan_path = paths.reports_dir() / f"release-plan-{datetime.now(UTC):%Y%m%d_%H%M%S}.json"
    save_json(plan_path, plan)
    log(f"计划已写入 {plan_path}")
    return {
        "jobs": job_ids,
        "mode": "production",
        "obfuscation": obfuscation,
        "dry_run": True,
        "release_plan_path": str(plan_path),
        "plan": plan,
    }


def _write_lineup_dbc(
    lineup: list[Resource],
    non_lineup: list[Resource],
    grouped_ops: dict[str, list[tuple[JobContext, dict[str, Any]]]],
) -> tuple[list[dict[str, Any]], PrunePlan, dict[str, int]]:
    """写入阵容 DBC 行（已有记录按计划重写）并修剪非阵容行。

    Returns:
        (DBC 审计记录, 修剪计划, {表名: 实际删除行数})。
    """
    phase("apply_dbc")
    log("写入阵容 DBC 行（已有记录按计划重写）...")
    dbc_audit = apply_dbc_operations(grouped_ops, force=True)

    phase("prune")
    log("修剪非阵容 DBC 行...")
    prune_plan = compute_prune_plan(
        lineup, non_lineup, publisher=publisher_table_ids(PRUNE_MIN_IDS)
    )
    pruned = apply_prune(prune_plan)
    for name, count in pruned.items():
        log(f"  {name}: 删除 {count} 行")
    log()
    return dbc_audit, prune_plan, pruned


def _run_release(
    snapshot: LineupSnapshot,
    non_lineup: list[Resource],
    shrink: list[str],
    obfuscation: str,
) -> dict[str, Any]:
    lineup = list(snapshot.resources)
    all_resources = lineup + non_lineup

    phase("jobs")
    log(f"创建/刷新 {len(lineup)} 个阵容任务并现场构建计划...")
    contexts = _build_contexts(lineup)
    grouped_ops = _collect_and_check(contexts)
    log("无 ID 冲突。\n")

    dbc_audit, prune_plan, pruned = _write_lineup_dbc(lineup, non_lineup, grouped_ops)

    phase("module_cleanup")
    log("模块 mounts/ 目录分流（目录集合 == 阵容）...")
    ensure_sql_symlink()
    cleanup_plan = plan_module_cleanup(sql_mounts_dir(), lineup, all_resources)
    cleanup_result = apply_module_cleanup(cleanup_plan)
    log(f"  {cleanup_result}\n")

    phase("gen_sql")
    log("生成模块 SQL...")
    sql_files, sql_entries, sql_summary = _generate_module_sql(contexts, dry_run=False)
    for entry in sql_summary["files"]:
        log(f"  [{entry['status']}] {entry['path']}")
    log()

    phase("build_mpq")
    log("构建 production MPQ...")
    retired_auto = prune_plan.retired_auto
    request = MpqBuildRequest(
        contexts=contexts,
        sql_files=sql_files,
        mode="production",
        obfuscation=obfuscation,
        manifest_extra={"retired_auto": retired_auto, "lineup_shrink": shrink},
        retired_auto=retired_auto,
    )
    mpq_path, job_assets, manifest = build_mpq(request)
    batch = mpq_path.parent.name
    log(f"  {mpq_path}\n")

    phase("report")
    log("生成校验报告...")
    report_path = write_validation_report(contexts, job_assets, batch)
    changelog_path = mpq_path.parent / "changelog.md"
    log("生成变更日志（changelog.md）...")
    changelog.write_changelog(
        mpq_path.parent, changelog.build_context(contexts, sql_files, manifest, report_path)
    )
    log("生成审计报告...")
    audit_path = write_audit_report(contexts, dbc_audit, sql_entries, manifest, batch)

    phase("finalize")
    log("更新任务状态与发布报告...")
    update_job_records(contexts, sql_files, mpq_path, report_path, audit_path)
    job_ids = [ctx.job_id for ctx in contexts]
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "batch": batch,
        "mode": "production",
        "obfuscation": obfuscation,
        "lineup": {"count": len(lineup), "job_ids": job_ids},
        "lineup_shrink": shrink,
        "dbc": {
            "pruned": pruned,
            "retired_auto": retired_auto,
            "publisher_protected": {
                name: list(table.publisher_ids)
                for name, table in prune_plan.tables.items()
                if table.publisher_ids
            },
            "actions": dict(Counter(record["action_taken"] for record in dbc_audit)),
        },
        "module_cleanup": cleanup_result,
        "sql": sql_summary,
        "paths": {
            "mpq": project_rel(mpq_path),
            "manifest": project_rel(mpq_path.parent / "manifest.json"),
            "validation_report": project_rel(report_path),
            "changelog": project_rel(changelog_path),
            "audit": project_rel(audit_path),
        },
    }
    release_report_path = mpq_path.parent / "release-report.json"
    save_json(release_report_path, report)
    save_json(paths.reports_dir() / f"release-{batch}.json", report)

    prune_old_builds(batch)
    log("发布构建完成。请核对三棵树的 git 差异后提交：主仓库 YAML、wow-dbc 子模块、MCC 模块。")
    log(f"校验报告：{report_path}")
    log(f"审计报告：{audit_path}")
    log(f"发布报告：{release_report_path}")
    return {
        "jobs": job_ids,
        "sql_files": [str(f) for f in sql_files],
        "mpq_path": str(mpq_path),
        "report_path": str(report_path),
        "audit_path": str(audit_path),
        "manifest_path": str(mpq_path.parent / "manifest.json"),
        "changelog_path": str(changelog_path),
        "release_report_path": str(release_report_path),
        "mode": "production",
        "obfuscation": obfuscation,
        "dry_run": False,
    }


def run_release_pipeline(
    *,
    dry_run: bool,
    obfuscation: str,
    accept_lineup_shrink: bool,
) -> dict[str, Any]:
    """``patch build --release`` 入口：按 YAML 阵容重建发布区。

    Raises:
        ReleasePreflightError: 现役补丁含非阵容 job 且未确认收缩（零写入）。
        DbcConflictError: 阵容内 DBC ID 冲突。
    """
    phase("lineup")
    resources = _load_resources()
    snapshot = derive_lineup(resources)
    _log_lineup(snapshot, len(resources))
    non_lineup = [resource for resource in resources if not resource.in_lineup]
    shrink = _guard_shrink(snapshot.job_ids, accept_lineup_shrink)
    if dry_run:
        return _plan_only(snapshot, non_lineup, shrink, obfuscation)
    return _run_release(snapshot, non_lineup, shrink, obfuscation)
