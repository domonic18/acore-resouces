"""patch 命令的终端渲染（表格 / 摘要），与命令定义分离。"""

from __future__ import annotations

from collections import Counter
from typing import Any, cast

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from app.patches.db_applier import JobApplyReport
from app.patches.lineup import LineupSnapshot, lineup_job_id
from app.resources.repository import resource_slug
from app.schemas.resource import STAGE_LABELS, Resource, ResourceStage

console = Console()

_BYTES_PER_UNIT = 1024
MPQ_FILE_PREVIEW_LIMIT = 20
MODULE_DIR_PREVIEW_LIMIT = 8


def format_size(size_bytes: int) -> str:
    """字节数转可读大小。"""
    size = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < _BYTES_PER_UNIT or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= _BYTES_PER_UNIT
    return f"{size_bytes} B"


def resource_name(resource: Resource) -> str:
    """展示名：官方名称优先，缺失时回落目录名（变装原生款回落短名）。"""
    return resource.official_db.name or resource_slug(resource)


def _mark(present: bool | None) -> str:
    return "?" if present is None else ("✓" if present else "✗")


# ---------------------------------------------------------------- 审计报告


def print_audit_report(report: dict[str, Any]) -> None:
    """渲染审计报告（DBC before→after / SQL / MPQ 清单）。"""
    print_audit_dbc(report.get("dbc", []))
    print_audit_sql(report.get("sql"))
    print_audit_mpq(report.get("mpq"))


def print_audit_dbc(entries: list[dict[str, Any]]) -> None:
    """渲染 DBC 字段变更表（before 删除线 → after）。"""
    table = Table(title="DBC 字段变更（before → after）")
    table.add_column("文件 · 记录", style="cyan")
    table.add_column("字段")
    table.add_column("变更")
    for entry in entries:
        record_label = f"{entry.get('dbc_file')}\n{entry.get('record_id')}"
        before = entry.get("before")
        after = entry.get("after") or {}
        skipped = entry.get("action_taken") == "skipped_existing"
        for field, new_value in after.items():
            old_value = before.get(field) if before else None
            if skipped:
                change = f"[yellow]源已存在，跳过（现值 {escape(str(old_value))}）[/yellow]"
            elif before is None:
                change = f"[dim]新增记录[/dim] → [green]{escape(str(new_value))}[/green]"
            else:
                change = (
                    f"[dim][s]{escape(str(old_value))}[/s][/dim] → "
                    f"[green]{escape(str(new_value))}[/green]"
                )
            table.add_row(escape(record_label), escape(str(field)), change)
        if not after:
            note = "源已存在，跳过" if skipped else "（无字段）"
            table.add_row(escape(record_label), "-", f"[yellow]{note}[/yellow]")
    console.print(table)
    console.print()


def print_audit_sql(sql: Any) -> None:
    """渲染 SQL 计划（任务切片为 dict，批次报告为 list）。"""
    entries = sql if isinstance(sql, list) else ([sql] if sql else [])
    if not entries:
        console.print("[yellow]无 SQL 计划[/yellow]\n")
        return
    for entry in entries:
        status = entry.get("status")
        marker = "[green]+[/green]" if status == "written" else "[dim]=[/dim]"
        suffix = "（新增）" if status == "written" else "（已存在，未重写）"
        console.print(f"{marker} {escape(str(entry.get('output_sql_file')))}{suffix}")
        for tbl in entry.get("tables", []):
            table_name = tbl.get("name", "?")
            records = tbl.get("records", [])
            for idx, record in enumerate(records):
                prefix = f"[{idx}]." if len(records) > 1 else ""
                for field, value in record.items():
                    console.print(
                        f"    {escape(table_name)}.{prefix}{escape(str(field))} = "
                        f"{escape(str(value))}"
                    )
        console.print()


def print_audit_mpq(mpq: dict[str, Any] | None) -> None:
    """渲染 MPQ 批次清单摘要。"""
    if not mpq:
        console.print("[yellow]无 MPQ 清单[/yellow]")
        return
    counts = mpq.get("counts_by_kind") or {}
    console.print(
        f"[bold]MPQ 批次[/bold] {escape(str(mpq.get('batch')))} · "
        f"混淆等级 {escape(str(mpq.get('obfuscation')))} · "
        f"文件数 {mpq.get('file_count', 0)}（{escape(str(counts))}）"
    )
    diff = mpq.get("diff")
    if diff is not None:
        console.print(
            f"  与上一批次 diff: 新增 {len(diff.get('added', []))} / "
            f"替换 {len(diff.get('replaced', []))} / 沿用 {len(diff.get('unchanged', []))}"
        )
    files = mpq.get("files", [])
    for entry in files[:MPQ_FILE_PREVIEW_LIMIT]:
        console.print(f"  {escape(str(entry.get('path')))}")
    if len(files) > MPQ_FILE_PREVIEW_LIMIT:
        console.print(f"  … 共 {len(files)} 个文件（--json 查看全量）")


# ------------------------------------------------------------ 发布构建 / SQL 导入


def print_release_result(result: dict[str, Any]) -> None:
    """发布构建的文本摘要：dry-run 列计划要点，实跑指向报告；明细在 JSON 文件里。"""
    jobs: list[str] = result["jobs"]
    if result["dry_run"]:
        plan: dict[str, Any] = result["plan"]
        console.print(
            f"[green]发布阵容 {len(jobs)} 只，计划已写入 {result['release_plan_path']}[/green]"
        )
        console.print("[yellow]dry-run：未建任务、未改 DBC / SQL / 模块目录 / MPQ。[/yellow]")
        shrink: list[str] = plan.get("lineup_shrink") or []
        console.print(
            f"阵容收缩（现役补丁有、阵容已无）{len(shrink)} 只：{', '.join(shrink) or '无'}"
        )
        console.print("DBC 修剪（将删 / 官方段保护 / 源表缺失）：")
        for name, table in plan.get("dbc_prune", {}).items():
            console.print(
                f"  {name}: {len(table['delete_ids'])} / {len(table['protected_ids'])} / "
                f"{len(table['missing_ids'])}"
            )
        cleanup: dict[str, Any] = plan.get("module_cleanup", {})
        console.print(
            f"模块目录（{cleanup.get('action')}）：删 {cleanup.get('delete_count')} 个、"
            f"保留 {cleanup.get('keep_count')} 个"
        )
        for reason, dirs in cleanup.get("delete", {}).items():
            shown = ", ".join(dirs[:MODULE_DIR_PREVIEW_LIMIT]) + (
                "…" if len(dirs) > MODULE_DIR_PREVIEW_LIMIT else ""
            )
            console.print(f"  [red]{escape(reason)}[/red] {len(dirs)} 个：{escape(shown)}")
        console.print(f"SQL 比对：{plan.get('sql', {}).get('counts')}")
        console.print(f"MPQ 混淆：{plan.get('obfuscation') or 'none'}")
        return
    console.print(
        f"[green]发布构建完成：阵容 {len(jobs)} 只，批次 mode=production，"
        f"混淆 {result.get('obfuscation') or 'none'}[/green]"
    )
    console.print(f"MPQ: {result['mpq_path']}")
    console.print(f"校验报告: {result['report_path']}")
    console.print(f"审计报告: {result['audit_path']}")
    console.print(f"发布报告: {result['release_report_path']}")
    console.print(
        "核对三棵树的 git 差异（主仓库 YAML、wow-dbc 子模块、MCC 模块）并提交后，再 patch publish。"
    )


def print_job_apply(report: JobApplyReport) -> None:
    """调试任务 SQL 导入 / 回滚；回滚逐条列出将执行的 DELETE。"""
    action = "回滚" if report.revert else "导入"
    console.print(
        f"[bold]{action}调试任务 {escape(report.job_id)}：{len(report.files)} 个文件[/bold]"
    )
    for path, statements in report.files:
        if statements:
            console.print(f"  [cyan]{escape(path.name)}[/cyan]（{len(statements)} 条 DELETE）")
            for statement in statements:
                console.print(f"      {escape(statement)}")
        else:
            console.print(f"  [cyan]{escape(path.name)}[/cyan]（整文件直连，不登记 updates）")
    if report.dry_run:
        console.print("[yellow]dry-run 预览，未写入数据库；加 --execute 执行[/yellow]")
        return
    for path in report.applied:
        console.print(f"[green]已{action}[/green] {escape(path.name)}")
    for path, message in report.failed:
        console.print(f"[red]{action}失败 {escape(path.name)}：{escape(message)}[/red]")
    console.print(
        f"共 {len(report.files)} 个文件：{len(report.applied)} 个成功、{len(report.failed)} 个失败"
    )


# ------------------------------------------------------------ 阵容 / 状态


def print_lineup(snapshot: LineupSnapshot, *, show_excluded: bool) -> None:
    """阵容表 + 不在阵容按原因计数（``--excluded`` 时列明细）。"""
    table = Table(title=f"发布阵容（{len(snapshot.resources)} 只）")
    table.add_column("任务", style="cyan")
    table.add_column("ID", justify="right")
    table.add_column("名称")
    table.add_column("阶段", style="green")
    for resource in snapshot.resources:
        table.add_row(
            lineup_job_id(resource),
            str(resource.id),
            escape(resource_name(resource)),
            resource.stage_label,
        )
    console.print(table)

    reasons: Counter[str] = Counter(item.reason for item in snapshot.excluded)
    summary = "；".join(f"{escape(reason)} × {count}" for reason, count in reasons.most_common())
    console.print(f"不在阵容 {len(snapshot.excluded)} 只：{summary or '无'}")
    if not show_excluded:
        console.print("[dim]明细加 --excluded；机读用 --json[/dim]")
        return
    excluded_table = Table(title="不在阵容明细")
    excluded_table.add_column("任务", style="cyan")
    excluded_table.add_column("名称")
    excluded_table.add_column("阶段", style="yellow")
    excluded_table.add_column("原因", style="magenta")
    for item in sorted(snapshot.excluded, key=lambda entry: entry.resource_id):
        stage_label = STAGE_LABELS.get(cast(ResourceStage, item.stage), item.stage)
        excluded_table.add_row(
            escape(item.job_id), escape(item.name), stage_label, escape(item.reason)
        )
    console.print(excluded_table)


def print_mount_status(status: dict[str, Any]) -> None:
    """这只坐骑在哪一层：阶段 / 任务 / 批次 / 测试库 / DBC 行。"""
    if status["in_lineup"]:
        lineup_note = "[green]在发布阵容[/green]"
    else:
        lineup_note = "[yellow]不在发布阵容（需 debug passed 且 added testing/official）[/yellow]"
    console.print(
        f"[bold]{escape(str(status['job_id']))} {escape(str(status['name']))}[/bold] · "
        f"{escape(str(status['stage_label']))} · {lineup_note}"
    )
    console.print(f"  YAML：debug={status['debug_status']}  added={status['added_status']}")
    job = status["job"]
    console.print(f"  调试任务：{job['status'] if job else '尚未创建'}")
    for label, key in (
        ("调试批次（staging）", "staging_batches"),
        ("发布批次（production）", "production_batches"),
    ):
        names = [str(item["batch_id"]) for item in status[key]]
        console.print(f"  {label}：{', '.join(names) or '无'}")
    console.print(f"  在现役发布补丁内：{'是' if status['in_production_batch'] else '否'}")
    test_db = status["test_db"]
    if test_db["imported"] is None:
        console.print(f"  测试库 SQL：未知（{escape(str(test_db['error']))}）")
    else:
        console.print(f"  测试库 SQL：{'已导入' if test_db['imported'] else '未导入'}")
    for table_name, row in status["dbc_rows"].items():
        console.print(
            f"  DBC {escape(str(table_name))}：工作区 {_mark(row['worktree'])} / "
            f"HEAD {_mark(row['head'])}  ids={row['record_ids']}"
        )
