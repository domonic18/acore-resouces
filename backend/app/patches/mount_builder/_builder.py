"""批量构建坐骑补丁的入口编排。

build_mount_patches 串起整个调试构建流水线：读任务 → 冲突检查 → 应用 DBC →
生成 SQL → 打包 MPQ → 校验报告 → 变更日志 → 审计报告 → 回写任务状态。
发布构建（``BuildOptions.release``）的流水线在 ``_release``，这里只做选项
校验与错误上下文补全。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.patches.audit_report import write_audit_report
from app.patches.build_log import log
from app.patches.context import JobContext, find_jobs
from app.patches.errors import DbcConflictError, MountPatchBuilderError
from app.resources import changelog

from ._dbc import apply_dbc_operations, check_conflicts, collect_dbc_operations
from ._mpq import MpqBuildRequest, build_mpq
from ._release import run_release_pipeline
from ._reports import (
    BatchArtifacts,
    clear_plans,
    dump_plans,
    prune_old_builds,
    update_job_records,
    write_validation_report,
)
from ._sql import generate_sql

OBFUSCATION_LEVELS = ("none", "basic")
# 调试构建默认不混淆——本地要用 mpqcli 抽查清单（arch/05 §14）。
DEBUG_OBFUSCATION = "none"
# 正式补丁默认混淆：剥除档案内 (listfile)/(attributes)，玩家不能用 MPQ 工具
# 枚举出补丁里有哪些自定义表与模型；publish 也只放行混淆批次。
RELEASE_OBFUSCATION = "basic"


@dataclass(frozen=True)
class BuildOptions:
    """一次构建的选项（与 ``patch build`` 的命令行开关一一对应）。

    Attributes:
        all_requested: 处理所有可处理状态的任务（调试构建）。
        job_ids: 指定任务 ID 列表（调试构建）。
        dry_run: 为 True 时只做校验并把计划写入任务目录 plans/，不修改任何源
            文件；发布构建只输出计划。
        force: 为 True 时已存在的 DBC 记录按计划强制重写（调试构建；SQL 按字节
            比较幂等，不受此开关影响）。
        obfuscation: MPQ 混淆等级 "none" / "basic"；缺省（None）按构建身份取：
            发布构建 basic，调试构建 none。
        release: 走发布流水线（``patch build --release``）：输入是 YAML 阵容而非
            任务列表，发布区重建为阵容的纯函数，批次 mode=production；
            all_requested / job_ids / force 被忽略。
        accept_lineup_shrink: 发布预检发现现役补丁含非阵容 job 时，为 True 才放行。
    """

    all_requested: bool = False
    job_ids: list[str] | None = None
    dry_run: bool = False
    force: bool = False
    obfuscation: str | None = None
    release: bool = False
    accept_lineup_shrink: bool = False

    def resolved_obfuscation(self) -> str:
        """按构建身份解析缺省混淆等级。

        Raises:
            MountPatchBuilderError: 混淆等级不在 ``OBFUSCATION_LEVELS`` 内。
        """
        if self.obfuscation is None:
            return RELEASE_OBFUSCATION if self.release else DEBUG_OBFUSCATION
        if self.obfuscation not in OBFUSCATION_LEVELS:
            raise MountPatchBuilderError(
                f"未知的混淆等级 {self.obfuscation!r}，可选：{', '.join(OBFUSCATION_LEVELS)}。"
            )
        return self.obfuscation


def build_mount_patches(options: BuildOptions) -> dict[str, Any]:
    """批量构建坐骑补丁的入口函数。

    Args:
        options: 构建选项（见 ``BuildOptions``）。

    Returns:
        包含 jobs, sql_files, mpq_path, report_path, mode, obfuscation 的字典；
        发布构建另含 release_report_path。

    Raises:
        ReleasePreflightError: 发布预检未通过（尚未改动任何文件）。
        DbcConflictError: 检测到 DBC ID 冲突。
        MountPatchBuilderError: 其他构建错误（含未知的混淆等级）。
    """
    obfuscation = options.resolved_obfuscation()
    try:
        if options.release:
            return run_release_pipeline(
                dry_run=options.dry_run,
                obfuscation=obfuscation,
                accept_lineup_shrink=options.accept_lineup_shrink,
            )
        return _build_debug(options, obfuscation)
    except MountPatchBuilderError as exc:
        # 构建中断时把涉及的任务带出来，调用方据此把任务标记为 failed
        if not exc.job_ids:
            exc.job_ids = list(options.job_ids) if options.job_ids else []
        raise


def _build_debug(options: BuildOptions, obfuscation: str) -> dict[str, Any]:
    """调试构建流水线（staging 批次）。"""
    contexts, rebuild_jobs = find_jobs(
        settings.patch_jobs_dir, options.all_requested, options.job_ids
    )
    _log_plan(contexts, rebuild_jobs)

    grouped_ops = collect_dbc_operations(contexts)
    log("检查 DBC ID 冲突...")
    conflicts = check_conflicts(grouped_ops)
    if conflicts:
        _log_conflicts(conflicts)
        raise DbcConflictError("存在 DBC ID 冲突，停止构建。", job_ids=sorted(conflicts))
    log("无冲突。\n")

    _dump_or_clear_plans(contexts, options.dry_run)

    log("应用 DBC 操作（直接编辑源 DBC）...")
    dbc_audit_records = apply_dbc_operations(
        grouped_ops, dry_run=options.dry_run, force=options.force
    )

    log("生成资源 SQL（调试构建：写入任务目录 sql/，不碰模块）...")
    sql_files, sql_entries = _generate_job_sql(contexts, options.dry_run)

    log("构建 MPQ...")
    request = MpqBuildRequest(contexts=contexts, sql_files=sql_files, obfuscation=obfuscation)
    mpq_path, job_assets, mpq_manifest = build_mpq(request, dry_run=options.dry_run)
    log(f"  {mpq_path}\n")

    log("生成校验报告...")
    report_path = write_validation_report(
        contexts, job_assets, mpq_path.parent.name, dry_run=options.dry_run
    )
    log(f"  {report_path}\n")

    changelog_path = mpq_path.parent / "changelog.md"
    if options.dry_run:
        log("干跑：跳过变更日志生成。\n")
    else:
        _write_changelog(contexts, sql_files, mpq_manifest, report_path, mpq_path.parent)

    log("生成审计报告...")
    audit_path = write_audit_report(
        contexts, dbc_audit_records, sql_entries, mpq_manifest, dry_run=options.dry_run
    )
    log(f"  {audit_path}\n")

    log("更新任务状态...")
    artifacts = BatchArtifacts(mpq_path, report_path, audit_path)
    update_job_records(contexts, sql_files, artifacts, dry_run=options.dry_run)

    if options.dry_run:
        log("干跑完成，未修改任何源文件。")
    else:
        prune_old_builds(artifacts.batch)
        log("构建完成。请手动提交 data/wow-dbc 子模块的 DBC 改动。")
        log(f"校验报告：{report_path}")
        log(f"审计报告：{audit_path}")

    return {
        "jobs": [ctx.job_id for ctx in contexts],
        "sql_files": [str(f) for f in sql_files],
        "mpq_path": str(mpq_path),
        "report_path": str(report_path),
        "audit_path": str(audit_path),
        "manifest_path": str(mpq_path.parent / "manifest.json"),
        "changelog_path": str(changelog_path),
        "mode": "staging",
        "obfuscation": obfuscation,
        "dry_run": options.dry_run,
    }


def _dump_or_clear_plans(contexts: list[JobContext], dry_run: bool) -> None:
    """试运行把审查计划落盘到各任务目录 plans/；正式构建清掉上次的计划。"""
    if not dry_run:
        clear_plans(contexts)
        return
    dump_plans(contexts)
    log(f"审查计划已写入各任务目录 plans/ 子目录（共 {len(contexts)} 个任务）。")
    log("本次是试运行：没有修改任何源文件。确认无误后再执行正式构建。\n")


def _log_plan(contexts: list[JobContext], rebuild_jobs: set[str]) -> None:
    """列出本轮要构建的任务与名称。"""
    log(f"将处理 {len(contexts)} 个资源：")
    for ctx in contexts:
        marker = "（重建：覆盖已有 DBC 记录）" if ctx.job_id in rebuild_jobs else ""
        name = ctx.resource.official_db.name or ctx.resource.model_folder
        log(f"  - {ctx.job_id}  {name}{marker}")
    log()


def _log_conflicts(conflicts: dict[str, list[tuple[str, int]]]) -> None:
    """按任务列出 DBC ID 冲突明细。"""
    log("发现 ID 冲突：")
    for job_id, items in conflicts.items():
        details = ", ".join(f"{dbc}#{rid}" for dbc, rid in items)
        log(f"  {job_id}: {details}")


def _generate_job_sql(
    contexts: list[JobContext],
    dry_run: bool,
) -> tuple[list[Path], list[dict[str, Any]]]:
    """逐任务生成调试 SQL（写入任务目录 sql/）。

    Returns:
        (文件路径列表, 审计条目)。
    """
    sql_files: list[Path] = []
    sql_entries: list[dict[str, Any]] = []
    for ctx in contexts:
        sql_result = generate_sql(ctx, output="job", dry_run=dry_run)
        resource_name = ctx.resource.official_db.name or ctx.resource.model_folder
        for f in sql_result.files:
            log(f"  {resource_name}：{f}")
            sql_files.append(f)
        wrote_any = any(r.status == "written" for r in sql_result.results)
        sql_entries.append(
            {
                "job_id": ctx.job_id,
                "output_sql_file": ctx.sql_plan.output_sql_file,
                "status": "written" if wrote_any else "already_exists",
                "tables": ctx.sql_plan.model_dump()["tables"],
            }
        )
    if not sql_files:
        log("  无新增 SQL（所有资源均已存在 SQL 文件）。")
    log()
    return sql_files, sql_entries


def _write_changelog(
    contexts: list[JobContext],
    sql_files: list[Path],
    mpq_manifest: dict[str, Any],
    report_path: Path,
    batch_dir: Path,
) -> None:
    """生成批次变更日志（AI 起草，失败回退模板）。"""
    log("生成变更日志（changelog.md）...")
    changelog_ctx = changelog.build_context(contexts, sql_files, mpq_manifest, report_path)
    changelog_source = changelog.write_changelog(batch_dir, changelog_ctx)
    changelog_path = batch_dir / "changelog.md"
    log(f"  {changelog_path}（{'AI 起草' if changelog_source == 'ai' else '模板生成'}）\n")
