"""DELETE 定位：按表推断 WHERE 子句、自定义物品边界与 SQL 字面量。

补丁 SQL 的每条 INSERT 前都先按本模块的子句 DELETE 旧行，重放才不撞主键；
loot 表的复用官方物品按 ``(Entry, Item)`` 删，自定义物品由文件头按 ``Item``
整体删除（逐记录再删是冗余）。
"""

from __future__ import annotations

from typing import Any

from app.dbc.constants import CUSTOM_ITEM_MIN_ENTRY
from app.patches.constants import (
    COMPOSITE_KEY_COLUMNS,
    LOOT_TABLES,
    TABLE_PRIMARY_KEYS,
)
from app.patches.errors import MountPatchBuilderError


def sql_value(value: Any) -> str:
    """将 Python 值转为 SQL 字面量。"""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    escaped = str(value).replace("'", "''")
    return f"'{escaped}'"


def is_custom_item(entry: Any) -> bool:
    """物品 entry 是否落在我们的自定义段（可按 Item 整体删除）。"""
    try:
        return int(entry) >= CUSTOM_ITEM_MIN_ENTRY
    except (TypeError, ValueError):
        return False


def build_delete_where_clause(table_name: str, record: dict[str, Any]) -> str | None:
    """根据表名构造 DELETE WHERE 子句；不支持主键推断时返回 None。"""
    if table_name in LOOT_TABLES:
        return _loot_where_clause(record)
    key_columns = COMPOSITE_KEY_COLUMNS.get(table_name)
    if key_columns is not None:
        return _where_clause(record, key_columns)
    pk_column = _primary_key_column(table_name)
    pk_value = record.get(pk_column)
    if pk_value is None:
        return None
    return f"`{pk_column}` = {sql_value(pk_value)}"


def _loot_where_clause(record: dict[str, Any]) -> str | None:
    """Loot 表按 (Entry, Item) 删；自定义物品已由文件头按 Item 整体删除，逐记录再删是冗余。"""
    item = record.get("Item")
    if item is not None and is_custom_item(item):
        return None
    entry = record.get("Entry")
    if entry is None or item is None:
        return None
    return f"`Entry` = {sql_value(entry)} AND `Item` = {sql_value(item)}"


def _where_clause(record: dict[str, Any], key_columns: tuple[str, ...]) -> str | None:
    """按给定列组拼等值 AND 条件；任一列缺失返回 None。"""
    values = [record.get(column) for column in key_columns]
    if any(value is None for value in values):
        return None
    return " AND ".join(
        f"`{column}` = {sql_value(value)}"
        for column, value in zip(key_columns, values, strict=True)
    )


def _primary_key_column(table_name: str) -> str:
    """单列主键表的 DELETE 定位列（复合键与 loot 表在 build_delete_where_clause 有专门分支）。

    Raises:
        MountPatchBuilderError: 表未登记——静默回退 ``ID`` 会让 DELETE 漏行，
            重放 INSERT 撞主键；新表必须先登记。
    """
    try:
        return TABLE_PRIMARY_KEYS[table_name]
    except KeyError:
        raise MountPatchBuilderError(
            f"表 {table_name} 没有登记 DELETE 定位列（TABLE_PRIMARY_KEYS），拒绝生成 SQL："
            "按 `ID` 猜列会漏删旧行，重放 INSERT 会撞主键"
        ) from None
