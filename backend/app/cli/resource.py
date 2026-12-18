"""资源管理 CLI：列表 / 详情 / 校验 / 导入 / 状态流转 / 字段更新 / 删除。"""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from app.schemas.resource import (
    ADDED_STATUS_LABELS,
    DEBUG_STATUS_LABELS,
    AddedStatus,
    DebugStatus,
    Mount,
    Npc,
    Pet,
    Resource,
)
from app.services import model_import, resource_store
from app.services.model_import import ModelImportError
from app.services.model_import_check import ImportCheckReport
from app.services.resource_validation import (
    check_duplicate_resource_ids,
    check_resource_relationships,
    format_duplicate_issue,
)

app = typer.Typer(help="资源管理命令")
console = Console()

TYPE_MAP = {"mount": "mount", "pet": "pet", "npc": "npc"}


@app.command("list", help="列出资源")
def list_resources(
    type: str | None = typer.Option(None, "--type", "-t", help="资源类型：mount/pet/npc"),
    search: str | None = typer.Option(None, "--search", "-s", help="关键词搜索"),
    added_status: AddedStatus | None = typer.Option(
        None, "--added-status", help="补丁添加状态：not_added/testing/official"
    ),
    debug_status: DebugStatus | None = typer.Option(
        None, "--debug-status", help="实测状态：pending/passed/failed"
    ),
) -> None:
    """按类型 / 关键词 / 状态筛选资源并以表格列出。"""
    resources = resource_store.list_resources(type)

    if search:
        search_lower = search.lower()
        resources = [
            r
            for r in resources
            if search_lower in r.model_folder.lower()
            or (r.official_db.name and search_lower in r.official_db.name.lower())
        ]

    if added_status is not None:
        resources = [r for r in resources if r.added_status == added_status]
    if debug_status is not None:
        resources = [r for r in resources if r.debug_status == debug_status]

    table = Table(title="资源列表")
    table.add_column("ID", style="cyan")
    table.add_column("类型", style="green")
    table.add_column("名称", style="magenta")
    table.add_column("模型文件夹", style="yellow")
    table.add_column("调试状态", style="blue")
    table.add_column("添加状态", style="blue")

    for r in resources:
        table.add_row(
            str(r.id),
            r.resource_type,
            r.official_db.name or "-",
            r.model_folder,
            DEBUG_STATUS_LABELS[r.debug_status],
            ADDED_STATUS_LABELS[r.added_status],
        )

    console.print(table)
    console.print(f"共 {len(resources)} 条记录")


@app.command("get", help="获取单个资源")
def get_resource(
    type: str = typer.Argument(..., help="资源类型：mount/pet/npc"),
    id: int = typer.Argument(..., help="资源 ID"),
) -> None:
    """以 JSON 打印单个资源的完整定义。"""
    resource = resource_store.load_resource(type, id)
    if not resource:
        console.print(f"[red]未找到 {type} ID={id}[/red]")
        raise typer.Exit(1)

    console.print_json(json.dumps(resource.model_dump(), ensure_ascii=False, indent=2))


@app.command("update", help="更新资源字段")
def update_resource(
    type: str = typer.Argument(..., help="资源类型：mount/pet/npc"),
    id: int = typer.Argument(..., help="资源 ID"),
    field: str = typer.Argument(..., help="字段路径，如 official_db.name=新名称"),
) -> None:
    """按「路径=值」更新单个字段（值按字符串写入）并回存 YAML。"""
    resource = resource_store.load_resource(type, id)
    if not resource:
        console.print(f"[red]未找到 {type} ID={id}[/red]")
        raise typer.Exit(1)

    if "=" not in field:
        console.print("[red]字段参数格式应为 key=value[/red]")
        raise typer.Exit(1)

    key, value = field.split("=", 1)
    data = resource.model_dump()
    parts = key.split(".")
    current = data
    for part in parts[:-1]:
        current = current[part]
    current[parts[-1]] = value

    schema_cls = {"mount": Mount, "pet": Pet, "npc": Npc}[type]
    updated = schema_cls(**data)
    resource_store.save_resource(updated)
    console.print(f"[green]已更新 {type} ID={id} {key}={value}[/green]")


@app.command("delete", help="删除资源")
def delete_resource(
    type: str = typer.Argument(..., help="资源类型：mount/pet/npc"),
    id: int = typer.Argument(..., help="资源 ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="跳过确认"),
) -> None:
    """删除资源 YAML（需 --yes 或交互确认）。"""
    if not yes:
        confirm = typer.confirm(f"确认删除 {type} ID={id}？")
        if not confirm:
            raise typer.Abort

    if resource_store.delete_resource(type, id):
        console.print(f"[green]已删除 {type} ID={id}[/green]")
    else:
        console.print(f"[red]未找到 {type} ID={id}[/red]")
        raise typer.Exit(1)


_LEVEL_STYLES = {"error": "red", "warning": "yellow", "info": "cyan"}


def _print_check_report(report: ImportCheckReport) -> None:
    table = Table(title="导入预检报告")
    table.add_column("级别", style="bold")
    table.add_column("说明")
    for issue in report.issues:
        style = _LEVEL_STYLES.get(issue.level, "white")
        table.add_row(f"[{style}]{issue.level}[/{style}]", issue.message)
    if not report.issues:
        table.add_row("[green]ok[/green]", "未发现问题")
    console.print(table)


@app.command("import", help="导入模型目录/zip 包，生成资源登记草稿")
def import_cmd(
    source: Path = typer.Argument(..., help="模型目录或 .zip 包路径"),
    type: str = typer.Argument("mount", help="资源类型：mount/pet/npc"),
    folder: str | None = typer.Option(
        None, "--folder", "-f", help="外层文件夹名（外部目录/zip 必填，约定 {英文名}{中文名}）"
    ),
    model_name: str | None = typer.Option(
        None, "--model-name", "-m", help="主模型 creature\\...\\x.m2（多 M2 时消歧）"
    ),
    id: int | None = typer.Option(None, "--id", help="资源 ID（默认自动分配 max+1）"),
    yes: bool = typer.Option(False, "--yes", "-y", help="跳过确认"),
) -> None:
    """导入模型目录 / zip 包：预检通过后生成登记草稿 YAML（execute 语义=写入）。"""
    if type not in TYPE_MAP:
        console.print(f"[red]未知资源类型：{type}（可选 mount/pet/npc）[/red]")
        raise typer.Exit(1)

    try:
        result = model_import.import_resource(
            source.expanduser(), type, folder=folder, model_name_hint=model_name, rid=id
        )
    except ModelImportError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    _print_check_report(result.report)
    draft = result.resource
    if draft is None:
        console.print(
            "[red]预检存在 error 级问题，未生成登记草稿（模型目录已就位，修复后可原地重跑）[/red]"
        )
        raise typer.Exit(1)

    assert draft.dbc.creature_model_data.model_name
    console.print(
        f"草稿：ID=[cyan]{draft.id}[/cyan] "
        f"model_folder=[yellow]{draft.model_folder}[/yellow] "
        f"主模型=[magenta]{draft.dbc.creature_model_data.model_name}[/magenta]"
    )
    console.print("状态默认 [blue]pending / not_added[/blue]——登记草稿，不是上线")
    if not yes:
        typer.confirm("生成登记草稿 YAML？", abort=True)
    path = resource_store.save_resource(draft)
    console.print(f"[green]已生成登记草稿：{path}[/green]")
    console.print(
        "[dim]后续：补全 official_db / 星级 / DBC·DB 字段 → /verify-model 调试"
        " → 通过后再进补丁[/dim]"
    )


@app.command("validate", help="校验资源")
def validate_resource(
    type: str | None = typer.Option(None, "--type", "-t", help="资源类型：mount/pet/npc"),
    id: int | None = typer.Option(None, "--id", "-i", help="资源 ID"),
) -> None:
    """校验资源必填字段、跨表关系与坐骑 ID 唯一性，有问题以退出码 1 结束。"""
    if type and id:
        found = resource_store.load_resource(type, id)
        if found is None:
            console.print(f"[red]未找到 {type} ID={id}[/red]")
            raise typer.Exit(1)
        resources = [found]
    else:
        resources = resource_store.list_resources(type)

    errors, relationship_issues, pet_missing_notes = _collect_resource_issues(resources)
    mount_resources = [r for r in resources if isinstance(r, Mount)]
    duplicate_issues = [
        format_duplicate_issue(issue) for issue in check_duplicate_resource_ids(mount_resources)
    ]

    _print_issues(errors, "red")
    _print_issues(relationship_issues, "yellow")
    _print_issues(pet_missing_notes, "dim")
    _print_issues(duplicate_issues, "red")

    if errors or relationship_issues or duplicate_issues:
        raise typer.Exit(1)

    console.print(f"[green]校验通过，共 {len(resources)} 条资源[/green]")


def _print_issues(lines: list[str], style: str) -> None:
    for line in lines:
        console.print(f"[{style}]{line}[/{style}]")


def _collect_resource_issues(
    resources: list[Resource],
) -> tuple[list[str], list[str], list[str]]:
    """逐资源检查必填字段与跨表关系。

    Returns:
        (错误, 关系问题, 宠物缺失提示)。宠物数据补全仍在逐只推进，缺失属常态：
        只提示不判失败。
    """
    errors: list[str] = []
    relationship_issues: list[str] = []
    pet_missing_notes: list[str] = []
    for r in resources:
        if not r.model_folder:
            errors.append(f"ID={r.id} 缺少 model_folder")
        tags = getattr(r, "tags", None) or []
        if not r.official_db.name and "no_official_data" not in tags:
            errors.append(f"ID={r.id} 缺少 official_db.name")
        issues, pet_notes = _relationship_issue_lines(r)
        relationship_issues.extend(issues)
        pet_missing_notes.extend(pet_notes)
    return errors, relationship_issues, pet_missing_notes


def _relationship_issue_lines(r: Resource) -> tuple[list[str], list[str]]:
    """把单资源的跨表关系检查结果转成输出行。

    Returns:
        (关系问题, 宠物缺失提示)。
    """
    issues: list[str] = []
    pet_notes: list[str] = []
    for check in check_resource_relationships(r):
        if check.status == "mismatch":
            values_str = ", ".join(
                f"{v.source}.{v.table}.{v.field}={v.value}" for v in check.values
            )
            issues.append(f"ID={r.id} {check.rule.name} 不一致: {values_str}")
        elif check.status == "missing":
            missing_fields = [
                f"{v.source}.{v.table}.{v.field}"
                for v in check.values
                if v.value is None or v.value == ""
            ]
            if missing_fields:
                line = f"ID={r.id} {check.rule.name} 缺失: {', '.join(missing_fields)}"
                if r.resource_type == "pet":
                    pet_notes.append(line)
                else:
                    issues.append(line)
    return issues, pet_notes
