"""补丁任务生命周期命令：export / build / publish。"""

from __future__ import annotations

from typing import Any

import typer
from rich.markup import escape

from app.audit.mount_view import build_patch_preview
from app.cli.patch._common import (
    _emit_json,
    _fail,
    _progress_to_stderr,
    _split_job_ids,
    app,
)
from app.cli.patch_views import console, print_release_result
from app.patches.constants import PRODUCTION_PATCH_NUMBER
from app.patches.exporter import create_patch_job, resolve_patch_resource
from app.patches.mount_builder import (
    BuildOptions,
    DbcConflictError,
    MountPatchBuilderError,
    ReleasePreflightError,
    build_mount_patches,
)
from app.patches.publisher import PatchPublisherError, publish_patches


@app.command("export", help="创建补丁任务（仅写任务元数据，构建时现场读取真相源）")
def export_patch(
    resource_type: str = typer.Option("mount", "--type", "-t", help="资源类型"),
    resource_id: int = typer.Option(..., "--id", "-i", help="资源 ID"),
    force: bool = typer.Option(
        False, "--force", help="预检存在 error 级问题时仍强制创建任务（warning 本就不阻断）"
    ),
    json_output: bool = typer.Option(False, "--json", help="以 JSON 输出结果或错误体"),
) -> None:
    """为单个资源创建补丁任务，创建前先跑与详情页同源的补丁预检。

    预检（``build_patch_preview``）纯读不落盘：关联不一致、ID 重复、必填缺失、
    除零引用、资产缺失等 error 级问题会阻止创建任务；``--force`` 放行并把问题
    原样带进输出，供确认无碍的场景使用。warning 级（已存在的 DBC 记录等）只提示。

    退出码：0 成功；1 资源不存在 / 类型不支持；4 预检未通过。
    """
    try:
        resource = resolve_patch_resource(resource_type, resource_id)
    except ValueError as exc:
        raise _fail(json_output, error=str(exc)) from exc

    with _progress_to_stderr(json_output):
        preview = build_patch_preview(resource)
    errors = [issue for issue in preview.issues if issue.severity == "error"]
    warnings = [issue for issue in preview.issues if issue.severity == "warning"]
    if errors and not force:
        raise _fail(
            json_output,
            error=f"预检未通过：{len(errors)} 个错误，未创建任务",
            hint="修复后重跑；确认无碍可加 --force 强制创建",
            details={"issues": [issue.model_dump() for issue in errors]},
            lines=[f"[{issue.code}] {issue.message}" for issue in errors],
            code=4,
        )

    try:
        manifest = create_patch_job(resource_type, resource_id)
    except ValueError as exc:
        raise _fail(json_output, error=str(exc)) from exc

    if json_output:
        _emit_json(
            {
                "ok": True,
                "job_id": manifest.job_id,
                "status": manifest.status,
                "resource_type": manifest.resource_type,
                "resource_id": manifest.resource_id,
                "forced": bool(errors),
                "preflight": {
                    "ready": preview.ready,
                    "errors": [issue.model_dump() for issue in errors],
                    "warnings": [issue.model_dump() for issue in warnings],
                },
            }
        )
        return

    console.print(f"[green]已创建补丁任务: {manifest.job_id}[/green]")
    console.print(f"任务目录: workspace/patch-jobs/{manifest.job_id}/（仅含 job.json）")
    console.print(
        f"资源真相源: data/resources/{manifest.resource_type}s/{manifest.resource_id:04d}-*.yaml"
    )
    for label, group in (
        (f"已按 --force 放行 {len(errors)} 个预检错误：", errors),
        (f"预检警告 {len(warnings)} 条（不阻断）：", warnings),
    ):
        if not group:
            continue
        console.print(f"[yellow]{label}[/yellow]")
        for issue in group:
            console.print(f"[yellow]  {escape('[' + issue.code + '] ' + issue.message)}[/yellow]")


@app.command("build", help="构建坐骑补丁（DBC/SQL/MPQ）；--release 走发布流水线")
def build_patch(
    all_requested: bool = typer.Option(False, "--all-requested", help="处理所有可处理状态的任务"),
    jobs: list[str] | None = typer.Option(
        None, "--jobs", help="指定任务 ID 列表（可重复，或逗号分隔）"
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="仅校验冲突并落盘审查计划，不修改源文件；--release 时输出结构化发布计划",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="已存在的 DBC 记录按计划强制重写（改已构建过的坐骑必须带）；"
        "SQL 不受影响，内容不变则不写",
    ),
    release: bool = typer.Option(
        False,
        "--release",
        help="发布构建：以 YAML 发布阵容（debug passed 且 added testing/official）为输入重建发布区"
        "（模块 SQL / wow-dbc / 阵容），批次 mode=production；忽略 --all-requested/--jobs/--force",
    ),
    accept_lineup_shrink: bool = typer.Option(
        False,
        "--accept-lineup-shrink",
        help="发布预检：现役补丁含非阵容 job 时确认收缩放行（先看 --dry-run 的 lineup_shrink）",
    ),
    obfuscation: str | None = typer.Option(
        None,
        "--obfuscation",
        help="MPQ 混淆等级 none|basic；缺省：--release 为 basic（正式补丁默认混淆），"
        "调试构建为 none",
    ),
    json_output: bool = typer.Option(
        False, "--json", help="以 JSON 输出结果或错误体（构建进度转 stderr）"
    ),
) -> None:
    """读取补丁任务并批量构建坐骑补丁；``--release`` 按 YAML 阵容重建发布区。

    退出码：0 成功；1 一般构建错误；2 DBC ID 冲突；3 发布预检未过（零写入）。
    """
    job_ids = _split_job_ids(jobs)
    if not release and not all_requested and not job_ids:
        raise _fail(json_output, error="请指定 --all-requested 或 --jobs（发布构建用 --release）")

    try:
        with _progress_to_stderr(json_output):
            result = build_mount_patches(
                BuildOptions(
                    all_requested=all_requested,
                    job_ids=job_ids,
                    dry_run=dry_run,
                    force=force,
                    obfuscation=obfuscation,
                    release=release,
                    accept_lineup_shrink=accept_lineup_shrink,
                )
            )
    except ReleasePreflightError as exc:
        raise _fail(
            json_output,
            error=str(exc),
            hint="核对 lineup_shrink：无误则加 --accept-lineup-shrink 重跑；有误则先修 YAML 状态",
            details={"lineup_shrink": exc.shrink, "job_ids": exc.job_ids},
            code=3,
        ) from exc
    except DbcConflictError as exc:
        raise _fail(json_output, error=str(exc), details={"job_ids": exc.job_ids}, code=2) from exc
    except MountPatchBuilderError as exc:
        raise _fail(json_output, error=str(exc), details={"job_ids": exc.job_ids}, code=1) from exc

    if json_output:
        _emit_json({"ok": True, **result})
        return
    if result.get("mode") == "production":
        print_release_result(result)
        return

    console.print(f"[green]处理任务: {', '.join(result['jobs'])}[/green]")
    sql_files = result.get("sql_files", [])
    if sql_files:
        for sql_file in sql_files:
            console.print(f"SQL: {sql_file}")
    else:
        console.print("SQL: (无新增)")
    console.print(f"MPQ: {result['mpq_path']}")
    console.print(f"校验报告: {result['report_path']}")
    console.print(f"审计报告: {result['audit_path']}")
    if not result["dry_run"]:
        console.print(f"变更日志: {result['changelog_path']}")
    else:
        console.print("[yellow]干跑完成，未修改任何文件。[/yellow]")


@app.command("publish", help="发布 MPQ 补丁到分发目录")
def publish_patch(
    start_number: int = typer.Option(
        PRODUCTION_PATCH_NUMBER,
        "--start-number",
        help="补丁编号（正式补丁统一 5 号，同名覆盖旧 5；6–9 硬拒绝）",
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="仅预览，不执行发布"),
    batch: list[str] = typer.Option(
        None, "--batch", help="只发布指定批次（可重复）；未发布的发布批次多于一个时必须指定"
    ),
    allow_missing_client_state: bool = typer.Option(
        False,
        "--allow-missing-client-state",
        help="发行方基线不可用时跳过行保全校验（默认拦截）",
    ),
    allow_unobfuscated: bool = typer.Option(
        False,
        "--allow-unobfuscated",
        help="批次未混淆（manifest obfuscation != basic）时放行（默认拦截；正式补丁默认 basic）",
    ),
    json_output: bool = typer.Option(False, "--json", help="以 JSON 输出结果或错误体"),
) -> None:
    """将 workspace/mpq/ 下未发布的批次移动发布到 workspace/dist/。

    MPQ 大文件移动改名（不重复占磁盘），manifest/readme 等元数据随发布
    复制到 dist，发布成功后清理构建侧批次目录。

    发布即上架：dist 下带 manifest 的批次会立即出现在玩家「补丁下载」页。

    只发布 ``patch build --release`` 产出的发布批次（mode=production）；调试批次
    （mode=staging 或分层前的无 mode 历史批次）一律拒绝。批次还必须是混淆的
    （manifest obfuscation=basic，``--release`` 缺省）——未混淆包默认拦截。

    发布前会校验补丁里的表是否覆盖客户端当前生效的全部行——MPQ 的 DBC 是
    整文件覆盖，少一行客户端就丢一件东西（2026-11-29 远征补给包图标消失
    即此因）。校验不通过会阻止发布。
    """
    try:
        result = publish_patches(
            start_number=start_number,
            dry_run=dry_run,
            batch_ids=list(batch) if batch else None,
            allow_missing_client_state=allow_missing_client_state,
            allow_unobfuscated=allow_unobfuscated,
        )
    except PatchPublisherError as exc:
        raise _fail(json_output, error=str(exc)) from exc
    except ValueError as exc:
        raise _fail(json_output, error=str(exc)) from exc

    if json_output:
        _emit_json({"ok": True, **result})
        return

    _print_publish_result(result)


def _print_publish_result(result: dict[str, Any]) -> None:
    """文本模式打印发布结果（归档 / 已发布 / dry-run 预览 / 跳过）。"""
    if result["archived"]:
        console.print("[yellow]已归档旧批次 -> workspace/dist-superseded/:[/yellow]")
        for name in result["archived"]:
            console.print(f"  {name}")

    if result["published"]:
        console.print("[green]已发布批次:[/green]")
        for item in result["published"]:
            console.print(f"  {item['batch']} -> {item['path']}")
        console.print("发布即上架，玩家可在「补丁下载」页获取。")
    elif result["preview"]:
        console.print("[yellow]将发布批次（dry-run 预览，未执行）:[/yellow]")
        for item in result["preview"]:
            console.print(f"  {item['batch']} -> {item['path']}（{item['patch_number']} 号）")
    else:
        console.print("workspace/mpq/ 中没有可发布的批次。")

    if result["skipped"]:
        console.print(f"[yellow]已跳过（已发布）: {', '.join(result['skipped'])}[/yellow]")
