"""物品建档器（docs/arch/09 §五）：测试库行 + Item.dbc → 物品 YAML 草稿。

本模块负责 DBC 对照、物品组装与紧凑 YAML 渲染；测试库查询与 TSV 解析在
``app.resources.item_adoption_sql``，MySQL / DBC 读取由 ``app.cli.item_adopt`` 注入。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.resources.item_validation import ITEM_EXPLICIT_TEMPLATE_FIELDS
from app.schemas.dbc import Item as DbcItem
from app.schemas.item import AcquisitionChannel, LootContent
from app.schemas.resource import (
    AddedStatus,
    DbcInfo,
    DbInfo,
    DebugStatus,
    Item,
    OfficialDbInfo,
)
from app.schemas.sql import ItemTemplate

# (dbc.item 字段名, item_template 字段名, Item.dbc 字段名)
_DBC_TEMPLATE_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("class_", "class_", "ClassID"),
    ("subclass", "subclass", "SubclassID"),
    ("material", "Material", "Material"),
    ("display_id", "displayid", "DisplayInfoID"),
    ("inventory_type", "InventoryType", "InventoryType"),
    ("sheath", "sheath", "SheatheType"),
)


def compose_dbc_item(
    dbc_values: Mapping[str, Any] | None, template: ItemTemplate
) -> tuple[DbcItem, list[str]]:
    """Item.dbc 行与 item_template 对照，生成 dbc.item；不一致以 item_template 为准。

    Returns:
        (dbc.item 模型, 一致性告警列表)。
    """
    warnings: list[str] = []
    record = dbc_values or {}
    if not record:
        warnings.append(
            f"Item.dbc 未找到 entry={template.entry} 的记录，dbc.item 按 item_template 生成"
        )
    fields: dict[str, Any] = {"id": template.entry}
    for dbc_attr, template_attr, dbc_label in _DBC_TEMPLATE_FIELDS:
        expected = getattr(template, template_attr)
        actual = record.get(dbc_label)
        if record and actual != expected:
            warnings.append(
                f"Item.dbc {dbc_label}={actual} 与 item_template.{template_attr}={expected} "
                "不一致，dbc.item 取 item_template 值（导出后将修正 DBC）"
            )
        fields[dbc_attr] = expected
    return DbcItem(**fields), warnings


@dataclass(frozen=True, kw_only=True)
class ItemBuildSpec:
    """组装物品草稿的输入规格。"""

    item_id: int
    template: ItemTemplate
    dbc_item: DbcItem
    icon_name: str | None
    acquisition: Sequence[AcquisitionChannel]
    contents: Sequence[LootContent]
    item_type: str | None = "其他"
    slug: str | None = None
    external_sql_owner: str | None = None
    debug_status: DebugStatus = DebugStatus.PASSED
    added_status: AddedStatus = AddedStatus.OFFICIAL


def build_item(spec: ItemBuildSpec) -> Item:
    """按输入规格组装物品资源草稿。"""
    return Item(
        id=spec.item_id,
        slug=spec.slug,
        item_type=spec.item_type,
        external_sql_owner=spec.external_sql_owner,
        debug_status=spec.debug_status,
        added_status=spec.added_status,
        acquisition=list(spec.acquisition),
        contents=list(spec.contents),
        official_db=OfficialDbInfo(name=spec.template.name, icon_name=spec.icon_name),
        dbc=DbcInfo(item=spec.dbc_item),
        db=DbInfo(item_template=spec.template),
    )


# -- 渲染 ---------------------------------------------------------------------


def _template_block(template: ItemTemplate) -> dict[str, Any]:
    """db.item_template 块：只写显式设置的字段；必写字段即使 None 也保留。"""
    required = set(ITEM_EXPLICIT_TEMPLATE_FIELDS)
    block: dict[str, Any] = {}
    for name, field in ItemTemplate.model_fields.items():
        if name not in template.model_fields_set:
            continue
        value = getattr(template, name)
        if value is None and name not in required:
            continue
        if name == "description" and value is None:
            value = ""
        block[field.alias or name] = value
    return block


def to_yaml_dict(item: Item) -> dict[str, Any]:
    """紧凑 YAML 块：只含物品相关字段（dbc.item / db.item_template），省略默认值。"""
    data: dict[str, Any] = {"id": item.id}
    if item.slug is not None:
        data["slug"] = item.slug
    if item.item_type is not None:
        data["item_type"] = item.item_type
    data["debug_status"] = item.debug_status.value
    data["added_status"] = item.added_status.value
    if item.external_sql_owner is not None:
        data["external_sql_owner"] = item.external_sql_owner
    if item.tags:
        data["tags"] = list(item.tags)
    if item.notes:
        data["notes"] = item.notes
    data["acquisition"] = [
        channel.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
        for channel in item.acquisition
    ]
    data["contents"] = [
        content.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
        for content in item.contents
    ]
    data["official_db"] = item.official_db.model_dump(mode="json", exclude_none=True)
    data["dbc"] = {"item": item.dbc.item.model_dump(mode="json", by_alias=True, exclude_none=True)}
    data["db"] = {"item_template": _template_block(item.db.item_template)}
    return data
