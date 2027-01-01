"""发布阵容、坐骑状态与调试 SQL 导入命令：lineup / status / db-apply。"""

from __future__ import annotations

import dataclasses
from typing import Any, NoReturn

import typer
from rich.markup import escape
from rich.table import Table

from app.cli.patch._common import _emit_json, _fail, app
from app.cli.patch_views import console, print_job_apply, print_lineup, print_mount_status
from app.patches.db_applier import (
    DbApplyError,
    DbApplyReport,
    apply_job_sql,
    apply_sql_files,
    collect_sql_files,
)
from app.patches.lineup import collect_mount_status, derive_lineup, lineup_job_id
from app.schemas.resource import Resource


@app.command("lineup", help="发布阵容：按 YAML 状态推导（debug passed 且 added testing/official）")
def lineup_cmd(
    json_output: bool = typer.Option(False, "--json", help="以 JSON 输出阵容与排除明细"),
    show_excluded: bool = typer.Option(
        False, "--excluded", help="文本模式下同时列出不在阵容的坐骑及原因"
    ),
) -> None:
    """阵容是 ``patch build --release`` 的输入，也是发布区（模块 SQL / wow-dbc）的目标集合。"""
    snapshot = derive_lineup()
    if json_output:
        _emit_json(
            {
                "ok": True,
                "count": len(snapshot.resources),
                "lineup": [_lineup_row(mount) for mount in snapshot.resources],
                "excluded": [dataclasses.asdict(item) for item in snapshot.excluded],
            }
        )
        return
    print_lineup(snapshot, show_excluded=show_excluded)


def _lineup_row(resource: Resource) -> dict[str, Any]:
    return {
        "job_id": lineup_job_id(resource),
        "id": resource.id,
        "name": resource.official_db.name or resource.model_folder,
        "stage": resource.stage,
        "stage_label": resource.stage_label,
        "debug_status": str(resource.debug_status),
        "added_status": str(resource.added_status),
    }


@app.command("status", help="查看一只坐骑所处的层：阶段 / 任务 / 批次 / 测试库 SQL / DBC 行")
def status_cmd(
    resource_id: int = typer.Option(..., "--id", "-i", help="坐骑 ID"),
    json_output: bool = typer.Option(False, "--json", help="以 JSON 输出完整状态"),
) -> None:
    """定位「这只坐骑现在到哪一步了」：YAML 阶段、调试任务、调试/发布批次、测试库与 DBC 行。"""
    try:
        status = collect_mount_status(resource_id)
    except LookupError as exc:
        raise _fail(json_output, error=str(exc)) from exc
    if json_output:
        _emit_json({"ok": True, **status})
        return
    print_mount_status(status)


@app.command("db-apply", help="把坐骑 SQL 导入测试服数据库（默认 dry-run 预览）")
def db_apply(
    resource_id: int | None = typer.Option(None, "--id", "-i", help="只处理指定坐骑 ID 的模块 SQL"),
    job: str | None = typer.Option(
        None,
        "--job",
        help="调试任务 ID（如 mount_0001）：直连导入该任务 sql/ 目录（不登记 updates），"
        "与 --id 互斥",
    ),
    revert: bool = typer.Option(
        False,
        "--revert",
        help="配合 --job：回滚该任务 SQL（只跑各文件 DELETE 与 lootid 还原、文件倒序）",
    ),
    execute: bool = typer.Option(False, "--execute", help="真正导入数据库（默认仅预览待导入清单）"),
    include_changed: bool = typer.Option(
        False, "--include-changed", help="连同「内容被改过」的文件一起重新导入"
    ),
    json_output: bool = typer.Option(False, "--json", help="以 JSON 输出结果或错误体"),
) -> None:
    """模块 SQL 经导入脚本入库并登记 ``updates``；``--job`` 直连导入调试任务 SQL。

    退出码：0 成功或 dry-run 预览；1 失败（含部分文件失败）。
    """
    if revert and not job:
        raise _fail(json_output, error="--revert 需要同时指定 --job mount_NNNN")
    if job and resource_id is not None:
        raise _fail(json_output, error="--id 与 --job 互斥")
    if job:
        _db_apply_job(job, revert=revert, execute=execute, json_output=json_output)
        return
    _db_apply_module(
        resource_id, execute=execute, include_changed=include_changed, json_output=json_output
    )


def _db_apply_job(job: str, *, revert: bool, execute: bool, json_output: bool) -> None:
    """调试任务 SQL 的直连导入 / 回滚（默认 dry-run 列计划）。"""
    try:
        report = apply_job_sql(job, revert=revert, dry_run=not execute)
    except DbApplyError as exc:
        raise _fail(json_output, error=str(exc)) from exc

    if json_output:
        _emit_json({"ok": not report.failed, **report.to_dict()})
    else:
        print_job_apply(report)
    if report.failed:
        raise typer.Exit(1)


def _module_report_payload(report: DbApplyReport, *, dry_run: bool) -> dict[str, Any]:
    return {
        "scope": "module",
        "dry_run": dry_run,
        "files": [
            {
                "path": str(state.path),
                "name": state.name,
                "status": state.status,
                "content_hash": state.content_hash,
                "applied_hash": state.applied_hash,
            }
            for state in report.states
        ],
        "imported": [state.name for state in report.imported],
        "failed": [{"name": state.name, "error": error} for state, error in report.failed],
    }


def _db_apply_module(
    resource_id: int | None,
    *,
    execute: bool,
    include_changed: bool,
    json_output: bool,
) -> None:
    """模块 SQL：对比仓库文件与线上 ``acore_world.updates``，导入尚未生效的文件。

    导入通过 acore-deploy 的 ``acore-update-db.sh`` 完成，成功后把文件登记进
    ``updates`` 表，与 AzerothCore 自动更新器保持一致。
    """
    files = collect_sql_files(resource_id)
    if not files:
        _exit_no_module_sql(execute=execute, json_output=json_output)

    try:
        report = apply_sql_files(
            files,
            include_changed=include_changed,
            dry_run=not execute,
            progress=None
            if json_output
            else (lambda message: console.print(f"[dim]{message}[/dim]")),
        )
    except DbApplyError as exc:
        raise _fail(json_output, error=str(exc)) from exc

    if json_output:
        _emit_json({"ok": not report.failed, **_module_report_payload(report, dry_run=not execute)})
        if report.failed:
            raise typer.Exit(1)
        return

    _print_db_apply_table(report)
    if not execute:
        console.print("[yellow]dry-run 预览，未写入数据库；加 --execute 执行[/yellow]")
        raise typer.Exit(0)

    for state, message in report.failed:
        console.print(f"[red]导入失败 {escape(state.name)}：{escape(message)}[/red]")
    console.print(f"[green]已导入 {len(report.imported)} 个文件[/green]")
    if report.failed:
        raise typer.Exit(1)


def _exit_no_module_sql(*, execute: bool, json_output: bool) -> NoReturn:
    """没有可导入的模块 SQL 文件：输出空结果后以 0 退出。"""
    if json_output:
        _emit_json(
            {
                "ok": True,
                "scope": "module",
                "dry_run": not execute,
                "files": [],
                "imported": [],
                "failed": [],
                "message": "没有找到坐骑 SQL 文件",
            }
        )
    else:
        console.print("[yellow]没有找到坐骑 SQL 文件[/yellow]")
    raise typer.Exit(0)


def _print_db_apply_table(report: DbApplyReport) -> None:
    """文本模式打印模块 SQL 导入状态表与汇总计数。"""
    table = Table(title="坐骑 SQL 导入状态")
    table.add_column("文件", style="cyan")
    table.add_column("状态")
    table.add_column("说明")
    for state in report.states:
        if state.status == "applied":
            table.add_row(escape(state.name), "[green]已导入[/green]", "内容与线上一致")
        elif state.status == "changed":
            table.add_row(
                escape(state.name),
                "[yellow]内容有改动[/yellow]",
                "线上哈希与本地不一致",
            )
        else:
            table.add_row(escape(state.name), "[red]未导入[/red]", "线上无此文件")
    console.print(table)

    console.print(
        f"共 {len(report.states)} 个文件："
        f"[red]{len(report.pending)} 个未导入[/red]、"
        f"[yellow]{len(report.changed)} 个内容有改动[/yellow]、"
        f"[green]{len(report.applied)} 个已是最新[/green]"
    )
