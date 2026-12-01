"""客户端状态命令行：查看客户端当前生效的内容与我们的差异。

补丁构建会依据客户端现状合并 DBC、跳过客户端已有的图标；本命令把同一份
视角暴露出来，便于人工核对「客户端现在用的是哪张表、我们的表少了什么」。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

from app.core.config import settings
from app.services.client_state import ClientState, dbc_ids, get_client_state, read_table_identity
from app.services.dbc_merge import merge_table

app = typer.Typer(help="客户端状态")
console = Console()

# 默认关注的表：补丁必发集 + 图标基础设施表
DEFAULT_TABLES = (
    "CreatureModelData.dbc",
    "CreatureDisplayInfo.dbc",
    "Spell.dbc",
    "Item.dbc",
    "SpellIcon.dbc",
    "ItemDisplayInfo.dbc",
)


@app.command("report", help="查看客户端当前生效的表与我们的差异")
def report(
    tables: list[str] = typer.Option(
        None, "--table", help="只检查指定表（可重复）；不指定则检查常用表"
    ),
    as_json: bool = typer.Option(False, "--json", help="输出机读 JSON"),
    client_dir: str = typer.Option(
        "", "--client-dir", help="客户端 Data 目录；缺省用配置 wow_client_data_dir"
    ),
) -> None:
    """列出客户端档案链、生效的表来源，以及合并后能补回多少行。

    补回数为 0 说明我们的表已经覆盖客户端；补回数大于 0 说明当前直接打包
    会让客户端丢内容（构建流程会自动合并，这里只是提前告知）。
    """
    state = ClientState(Path(client_dir)) if client_dir else get_client_state()
    targets = list(tables) if tables else list(DEFAULT_TABLES)

    if not state.available:
        message = f"客户端目录不可用：{state.client_dir}"
        if as_json:
            console.print_json(
                json.dumps({"available": False, "client_dir": str(state.client_dir)})
            )
        else:
            console.print(f"[red]{message}[/red]")
        raise typer.Exit(1)

    results: list[dict[str, Any]] = []
    staging = settings.project_root / "workspace" / "client-state" / "report"
    for table in targets:
        our_path = settings.wow_dbc_dir / table
        if not our_path.is_file():
            continue
        # 我们自己那张表当参照物：数字形态的文件名不含表名，靠它辨认。
        copies = state.resolve_dbc_copies(
            table, reference=read_table_identity(our_path), scope="publisher"
        )
        client_paths = [state.extract_table(copy, name=table) for copy in copies]
        details = [
            {
                "archive": copy.archive.label,
                "form": copy.form,
                "rows": len(dbc_ids(path.read_bytes())),
            }
            for copy, path in zip(copies, client_paths)
        ]
        merged = merge_table(
            table,
            our_path,
            staging / table,
            client_paths,
            client_source=copies[0].archive.label if copies else None,
            client_form=copies[0].form if copies else None,
            client_copies=details,
        )
        entry = merged.to_dict()
        entry["client_dir"] = str(state.client_dir)
        results.append(entry)

    if as_json:
        console.print_json(
            json.dumps(
                {"available": True, "archives": state.describe()["archives"], "tables": results},
                ensure_ascii=False,
            )
        )
        return

    table_view = Table(title="客户端生效表 vs 我们的表", show_lines=False)
    table_view.add_column("表")
    table_view.add_column("客户端来源")
    table_view.add_column("形态")
    table_view.add_column("副本", justify="right")
    table_view.add_column("客户端行", justify="right")
    table_view.add_column("我们的行", justify="right")
    table_view.add_column("合并后", justify="right")
    table_view.add_column("补回", justify="right")
    table_view.add_column("冲突", justify="right")
    for entry in results:
        table_view.add_row(
            str(entry["table"]),
            str(entry["client_source"] or "-"),
            str(entry["client_form"] or "-"),
            str(len(entry["client_copies"])),
            str(entry["client_rows"]),
            str(entry["our_rows"]),
            str(entry["merged_rows"]),
            str(entry["restored_count"]),
            str(entry["conflict_count"]),
        )
    console.print(table_view)
    for entry in results:
        if entry["restored_count"]:
            console.print(
                f"[yellow]{entry['table']}[/yellow] 客户端有我们没有的行："
                f"{entry['restored_ids'][:10]}"
                f"{' …' if int(entry['restored_count']) > 10 else ''}"
            )
        copies = entry["client_copies"]
        if len(copies) > 1:
            console.print(
                f"  {entry['table']} 的客户端副本："
                + "、".join(f"{c['archive']}({c['form']},{c['rows']}行)" for c in copies)
            )


@app.command("archives", help="列出客户端档案链与加载优先级")
def archives(
    client_dir: str = typer.Option(
        "", "--client-dir", help="客户端 Data 目录；缺省用配置 wow_client_data_dir"
    ),
) -> None:
    """按客户端加载顺序列出全部 MPQ 档案（越大越后加载、越优先）。"""
    state = ClientState(Path(client_dir)) if client_dir else get_client_state()
    if not state.available:
        console.print(f"[red]客户端目录不可用：{state.client_dir}[/red]")
        raise typer.Exit(1)
    view = Table(title="客户端档案链（加载顺序由低到高）")
    view.add_column("组")
    view.add_column("角色")
    view.add_column("文件")
    for archive in state.archives():
        view.add_row(str(archive.order_key[0]), archive.role.value, archive.label)
    console.print(view)
