"""工作区清理命令：clean。"""

from __future__ import annotations

import typer
from rich.table import Table

from app.cli.patch._common import app
from app.cli.patch_views import console, format_size
from app.patches.workspace_cleaner import clean_workspace


@app.command("clean", help="清理工作区中间产物（默认 dry-run 预览，--execute 才真正删除）")
def clean_workspace_cmd(
    execute: bool = typer.Option(False, "--execute", help="真正执行删除（默认仅预览）"),
    older_than: int | None = typer.Option(None, "--older-than", help="仅清理 N 天前的产物"),
    include_published: bool = typer.Option(False, "--include-published", help="包含已发布批次"),
    include_jobs: bool = typer.Option(
        False,
        "--include-jobs",
        help="包含任务记录（requested、发布阵容与所在调试批次仍保留的任务永不删除）",
    ),
    keep_latest: int = typer.Option(
        1, "--keep-latest", help="保留最新 N 个未发布调试批次（待部署/验证），0 表示不保留"
    ),
) -> None:
    """预览或清理工作区中间产物（未发布 MPQ 批次 / 未发布报告 / 超出留存的归档）。"""
    if keep_latest < 0:
        console.print("[red]--keep-latest 不能为负数[/red]")
        raise typer.Exit(1)
    if execute:
        typer.confirm(
            "确认清理？发布批次、已发布批次与最新未发布批次默认跳过，dist 与真相源永不受影响",
            abort=True,
        )

    result = clean_workspace(
        execute=execute,
        older_than_days=older_than,
        include_published=include_published,
        include_jobs=include_jobs,
        keep_latest=keep_latest,
    )

    if result["targets"]:
        table = Table(title="清理目标")
        table.add_column("路径", style="cyan")
        table.add_column("大小", style="yellow", justify="right")
        table.add_column("原因", style="magenta")
        for target in result["targets"]:
            table.add_row(target["path"], format_size(target["size_bytes"]), target["reason"])
        console.print(table)
    else:
        console.print("没有可清理的产物。")

    if result["skipped"]:
        skipped_table = Table(title="跳过项")
        skipped_table.add_column("路径", style="cyan")
        skipped_table.add_column("原因", style="magenta")
        for item in result["skipped"]:
            skipped_table.add_row(item["path"], item["reason"])
        console.print(skipped_table)

    console.print(f"总计可释放: [yellow]{format_size(result['total_size_bytes'])}[/yellow]")

    if result["errors"]:
        for err in result["errors"]:
            console.print(f"[red]删除失败 {err['path']}: {err['error']}[/red]")

    if result["dry_run"]:
        console.print("[yellow]dry-run 预览，未删除任何文件；加 --execute 执行[/yellow]")
    else:
        console.print(f"[green]清理完成，共删除 {len(result['targets'])} 个目录[/green]")
