"""补丁任务查看与管理命令：list / get / update / audit / delete。"""

from __future__ import annotations

import json
from typing import Any

import typer
from rich.markup import escape
from rich.table import Table

from app.audit.patch import load_audit_by_batch, load_audit_by_job
from app.cli.patch._common import app
from app.cli.patch_views import console, print_audit_report
from app.core import paths
from app.patches.exporter import (
    delete_patch_job,
    get_patch_job,
    list_patch_jobs,
    update_patch_job_status,
)
from app.schemas.patch import PatchJobStatus


@app.command("list", help="列出补丁任务")
def list_patches(
    resource_type: str | None = typer.Option(None, "--type", "-t", help="资源类型"),
    resource_id: int | None = typer.Option(None, "--id", "-i", help="资源 ID"),
    status: PatchJobStatus | None = typer.Option(None, "--status", "-s", help="任务状态"),
    page: int = typer.Option(1, "--page", "-p", help="页码"),
    page_size: int = typer.Option(20, "--page-size", "-n", help="每页数量"),
) -> None:
    """列出补丁任务。"""
    result = list_patch_jobs(
        resource_type=resource_type,
        resource_id=resource_id,
        status=status,
        page=page,
        page_size=page_size,
    )

    table = Table(title="补丁任务列表")
    table.add_column("Job ID", style="cyan")
    table.add_column("资源", style="magenta")
    table.add_column("状态", style="green")
    table.add_column("创建时间", style="yellow")

    for item in result["items"]:
        table.add_row(
            item["job_id"],
            f"{item['resource_type']}-{item['resource_id']:04d} {item['resource_name']}",
            item["status"],
            item["created_at"],
        )

    console.print(table)
    console.print(f"共 {result['total']} 条记录，第 {result['page']} 页")


@app.command("get", help="查看补丁任务详情")
def get_patch(
    job_id: str = typer.Argument(..., help="任务 ID"),
) -> None:
    """查看单个补丁任务详情。"""
    manifest = get_patch_job(job_id)
    if manifest is None:
        console.print(f"[red]未找到任务 {job_id}[/red]")
        raise typer.Exit(1)

    console.print_json(json.dumps(manifest.model_dump(), ensure_ascii=False, indent=2))


@app.command("update", help="更新补丁任务状态")
def update_patch(
    job_id: str = typer.Argument(..., help="任务 ID"),
    status: PatchJobStatus = typer.Argument(..., help="新状态: requested/generated/applied/failed"),
    summary: str | None = typer.Option(None, "--summary", help="摘要"),
) -> None:
    """更新补丁任务状态。"""
    manifest = update_patch_job_status(job_id, status=status, summary=summary)
    if manifest is None:
        console.print(f"[red]未找到任务 {job_id}[/red]")
        raise typer.Exit(1)

    console.print(f"[green]已更新 {job_id} 状态为 {status}[/green]")


@app.command("audit", help="查看补丁审计报告（任务 ID 或批次时间戳）")
def audit_patch(
    key: str = typer.Argument(
        ..., help="任务 ID（如 mount_0091）或批次时间戳（如 20260906_102929）"
    ),
    json_output: bool = typer.Option(False, "--json", help="以 JSON 输出完整报告"),
) -> None:
    """查看字段级审计报告（DBC before→after / SQL / MPQ 清单）。"""
    try:
        if paths.is_batch_name(key):
            report: dict[str, Any] = load_audit_by_batch(key)
            console.print(
                f"[bold]批次审计 · {escape(key)} · {len(report.get('job_ids', []))} 个任务[/bold]\n"
            )
        else:
            report = load_audit_by_job(key)
            console.print(
                f"[bold]任务审计 · {escape(key)} "
                f"{escape(str(report.get('resource_name') or ''))}[/bold]\n"
            )
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    if json_output:
        console.print_json(json.dumps(report, ensure_ascii=False, indent=2))
        return

    print_audit_report(report)


@app.command("delete", help="删除补丁任务（仅移除任务目录，不影响真相源与已生成产物）")
def delete_patch(
    job_id: str = typer.Argument(..., help="任务 ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="跳过确认"),
) -> None:
    """删除单个补丁任务目录。"""
    manifest = get_patch_job(job_id)
    if manifest is None:
        console.print(f"[red]未找到任务 {job_id}[/red]")
        raise typer.Exit(1)

    console.print(
        f"任务: {job_id}（{manifest.resource_type}-{manifest.resource_id:04d} "
        f"{manifest.resource_name}，状态 {manifest.status}）"
    )
    if not yes:
        typer.confirm("确认删除？仅移除任务目录，不影响真相源与已生成产物", abort=True)

    try:
        delete_patch_job(job_id)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    console.print(f"[green]已删除任务 {job_id}[/green]")
