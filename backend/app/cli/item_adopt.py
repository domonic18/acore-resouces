"""物品建档导入器 ``adopt-item``：测试库 + Item.dbc → 物品 YAML 草稿（docs/arch/09 §五）。

取值 / 解析 / 渲染纯函数在 ``app.resources.item_adoption``；本模块负责取数
（``db_applier.mysql`` + ``dbc`` 只读查询）、校验、输出与可选落盘。只建档不写库。
"""

from __future__ import annotations

from typing import Any

import typer
import yaml
from rich.console import Console
from rich.markup import escape

from app.dbc import query as dbc_query
from app.dbc import reader as dbc_reader
from app.dbc.registry import ITEM as ITEM_DBC
from app.patches.db_applier import mysql as db_mysql
from app.patches.db_applier.errors import DbApplyError
from app.resources import item_adoption, item_adoption_sql, store
from app.resources.item_validation import check_item_rules
from app.schemas.item import ITEM_TYPES, AcquisitionChannel
from app.schemas.resource import AddedStatus, DebugStatus, Item

console = Console(stderr=True)

_ADOPT_ERRORS = (DbApplyError, dbc_reader.DbcFileNotFoundError, ValueError)


def _next_item_id() -> int:
    """现有物品资源的最大 ID + 1。"""
    return max((resource.id for resource in store.list_resources("item")), default=0) + 1


def _dbc_values(entry: int) -> dict[str, Any] | None:
    """Item.dbc 单条记录 → {字段名: 值}；记录缺失返回 None。"""
    record = dbc_reader.get_record(ITEM_DBC.name, entry)
    if record is None:
        return None
    return {field["name"]: field["value"] for field in record["fields"]}


def _icon_name(display_id: int | None) -> str | None:
    """按 ItemDisplayInfo.dbc 记录 ID 取图标名。"""
    if display_id is None:
        return None
    info = dbc_query.get_item_display_info(display_id)
    return info.icon_name if info else None


def _adopt(
    *,
    entry: int,
    item_id: int,
    slug: str | None,
    item_type: str,
    external_sql_owner: str | None,
    debug_status: DebugStatus,
    added_status: AddedStatus,
) -> tuple[Item, list[str]]:
    """读取测试库与 DBC 并组装物品草稿。

    Returns:
        (物品资源草稿, Item.dbc 一致性告警)。

    Raises:
        LookupError: item_template 无该 entry。
    """
    template = item_adoption_sql.parse_item_template(
        db_mysql.run_mysql(item_adoption_sql.sql_item_template(entry))
    )
    if template is None:
        raise LookupError(f"item_template 未找到 entry={entry}")

    contents = item_adoption_sql.parse_contents(
        db_mysql.run_mysql(item_adoption_sql.sql_item_contents(entry))
    )
    acquisition: list[AcquisitionChannel] = [
        *item_adoption_sql.parse_loot_refs(
            db_mysql.run_mysql(item_adoption_sql.sql_loot_refs(entry))
        ),
        *item_adoption_sql.parse_vendor_refs(
            db_mysql.run_mysql(item_adoption_sql.sql_vendor_refs(entry))
        ),
        *item_adoption_sql.parse_quest_refs(
            db_mysql.run_mysql(item_adoption_sql.sql_quest_refs(entry)), entry
        ),
    ]
    dbc_item, warnings = item_adoption.compose_dbc_item(_dbc_values(entry), template)
    item = item_adoption.build_item(
        item_adoption.ItemBuildSpec(
            item_id=item_id,
            template=template,
            dbc_item=dbc_item,
            icon_name=_icon_name(dbc_item.display_id),
            acquisition=acquisition,
            contents=contents,
            item_type=item_type,
            slug=slug,
            external_sql_owner=external_sql_owner,
            debug_status=debug_status,
            added_status=added_status,
        )
    )
    return item, warnings


def register(app: typer.Typer) -> None:
    """把 ``adopt-item`` 命令挂到资源命令组。"""

    @app.command(
        "adopt-item",
        help="从测试库（item_template / loot / vendor / quest）+ Item.dbc 生成物品 YAML 草稿",
    )
    def adopt_item(
        entry: int = typer.Option(..., "--entry", "-e", help="物品 entry（item_template.entry）"),
        item_id: int | None = typer.Option(None, "--id", help="资源 ID（缺省 max+1）"),
        slug: str | None = typer.Option(None, "--slug", help="ASCII 短名（缺省由物品名派生）"),
        item_type: str = typer.Option(
            "其他", "--item-type", help=f"物品类型：{'/'.join(ITEM_TYPES)}"
        ),
        external_sql_owner: str | None = typer.Option(
            None, "--external-sql-owner", help="SQL 由该外部模块维护（只管理元数据）"
        ),
        debug_status: DebugStatus = typer.Option(DebugStatus.PASSED, "--debug-status"),
        added_status: AddedStatus = typer.Option(AddedStatus.OFFICIAL, "--added-status"),
        write: bool = typer.Option(False, "--write", help="写入资源 YAML（缺省只打印）"),
    ) -> None:
        """导入物品元数据：打印 YAML，``--write`` 时落盘。"""
        if item_type not in ITEM_TYPES:
            console.print(f"[red]未知物品类型：{item_type}（可选 {'/'.join(ITEM_TYPES)}）[/red]")
            raise typer.Exit(1)

        try:
            item, warnings = _adopt(
                entry=entry,
                item_id=item_id if item_id is not None else _next_item_id(),
                slug=slug,
                item_type=item_type,
                external_sql_owner=external_sql_owner,
                debug_status=debug_status,
                added_status=added_status,
            )
        except LookupError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(1) from exc
        except _ADOPT_ERRORS as exc:
            console.print(f"[red]建档失败：{exc}[/red]")
            raise typer.Exit(1) from exc

        for warning in warnings:
            console.print(f"[yellow]{escape(warning)}[/yellow]")

        issues = check_item_rules(item, peers=store.list_resources("item"))
        for issue in issues:
            style = "red" if issue.severity == "error" else "yellow"
            console.print(f"[{style}]{escape(f'[{issue.code}] {issue.message}')}[/{style}]")
        if any(issue.severity == "error" for issue in issues):
            raise typer.Exit(1)

        data = item_adoption.to_yaml_dict(item)
        if write:
            path = store.save_resource(item, data=data)
            console.print(f"[green]已写入 {path}[/green]")
            return
        typer.echo(yaml.safe_dump(data, allow_unicode=True, sort_keys=False))
