"""变装任务校验（docs/arch/08 §三校验 1–6 的计划侧）。

YAML 字段间的公式与固定值（entry = 97000 + id、物品口径、CMD/CDI 公式）由
``app.resources.validation`` 负责；这里核对 SQL/DBC 计划将要落盘的行、源 DBC
存在性、获取渠道与素材目录。自带模型的款另由 ``_validation`` 复用坐骑的
模型路径 / 资产闭包检查。
"""

from __future__ import annotations

from typing import Any

from app.core.paths import wow_dbc_dir
from app.dbc.registry import CREATURE_DISPLAY_INFO, ITEM
from app.patches.constants import LOOT_TABLES, SqlTable
from app.patches.context import JobContext
from app.preview.asset_resolver import resolve_resource_dir
from app.resources.costume_validation import (
    COSTUME_ENTRY_BASE,
    COSTUME_ITEM_SPEC,
    COSTUME_QUALITY_VALUES,
)
from app.schemas.patch import DbcPlan
from app.schemas.resource import Costume

from ._checks import ValidationResult, find_sql_record
from ._dbc import record_by_id


def check_costume_job(ctx: JobContext, sql_plan: dict[str, Any]) -> list[ValidationResult]:
    """变装任务校验：物品链 / 图标 / 物品口径 / 渠道 / 形态 Display / 模型目录。"""
    resource = ctx.resource
    if not isinstance(resource, Costume):  # 任务上下文按类型分流，此处只做类型收窄
        return []
    item_fields = _planned_item_fields(ctx.dbc_plan, resource)
    return [
        _entry_chain_check(resource, sql_plan),
        _icon_check(sql_plan, item_fields),
        *_item_spec_checks(sql_plan, item_fields),
        _channel_check(sql_plan),
        _display_check(resource),
        _model_dir_check(resource),
    ]


def _planned_item_fields(dbc_plan: DbcPlan, resource: Costume) -> dict[str, Any]:
    """Item.dbc 计划中该物品行的字段（计划缺失时为空 dict）。"""
    item_id = resource.dbc.item.id
    if item_id is None:
        return {}
    for plan_file in dbc_plan.plans:
        if plan_file.dbc_file != ITEM.name:
            continue
        for op in plan_file.operations:
            if op.record_id == int(item_id):
                return op.fields
    return {}


def _entry_chain_check(resource: Costume, sql_plan: dict[str, Any]) -> ValidationResult:
    """校验 1：item_template.entry = costume.item_entry = Item.dbc ID = 97000 + id。"""
    expected = COSTUME_ENTRY_BASE + resource.id
    item_row = find_sql_record(sql_plan, SqlTable.ITEM_TEMPLATE) or {}
    costume_row = find_sql_record(sql_plan, SqlTable.COSTUME) or {}
    actual = {
        "item_template.entry": item_row.get("entry"),
        "costume.item_entry": costume_row.get("item_entry"),
        "Item.dbc ID": resource.dbc.item.id,
    }
    return ValidationResult(
        name="costume_item_entry_chain",
        passed=all(value == expected for value in actual.values()),
        expected=expected,
        actual=actual,
        message="item_template.entry、costume.item_entry 与 Item.dbc ID 必须一致，"
        "且等于 97000 + 资源 id",
    )


def _icon_check(sql_plan: dict[str, Any], item_fields: dict[str, Any]) -> ValidationResult:
    """校验 2：item_template.displayid 与 Item.dbc DisplayInfoID 一致且非 0。"""
    item_row = find_sql_record(sql_plan, SqlTable.ITEM_TEMPLATE) or {}
    sql_display = item_row.get("displayid")
    dbc_display = item_fields.get("DisplayInfoID")
    return ValidationResult(
        name="costume_icon_display_matches",
        passed=bool(sql_display) and sql_display == dbc_display,
        expected="item_template.displayid == Item.dbc DisplayInfoID > 0",
        actual={"displayid": sql_display, "DisplayInfoID": dbc_display},
        message="物品图标：item_template.displayid 必须与 Item.dbc DisplayInfoID 一致"
        "且大于 0（全部变装统一 INV_Misc_Orb_02）",
    )


def _item_spec_checks(
    sql_plan: dict[str, Any], item_fields: dict[str, Any]
) -> list[ValidationResult]:
    """校验 3：SQL 行的物品口径固定值、品质取值；class/subclass/Material 与 Item.dbc 一致。"""
    item_row = find_sql_record(sql_plan, SqlTable.ITEM_TEMPLATE) or {}
    mismatches = {
        name: item_row.get(name)
        for name, expected in COSTUME_ITEM_SPEC
        if item_row.get(name) != expected
    }
    quality = item_row.get("Quality")
    paired = {
        "class": (item_row.get("class"), item_fields.get("ClassID")),
        "subclass": (item_row.get("subclass"), item_fields.get("SubclassID")),
        "Material": (item_row.get("Material"), item_fields.get("Material")),
    }
    return [
        ValidationResult(
            name="costume_item_spec",
            passed=not mismatches,
            expected=dict(COSTUME_ITEM_SPEC),
            actual=mismatches or "全部一致",
            message="物品口径：spellid_1=18282、spelltrigger_1=0、spellcharges_1=0、"
            "spellcooldown_1=-1、InventoryType=0",
        ),
        ValidationResult(
            name="costume_item_quality",
            passed=quality in COSTUME_QUALITY_VALUES,
            expected=list(COSTUME_QUALITY_VALUES),
            actual=quality,
            message="物品品质：Quality 只能是 3（蓝：精英怪 / 五人本 Boss）"
            "或 4（紫：团本 Boss / 阵营首领）",
        ),
        ValidationResult(
            name="costume_item_class_matches_item_dbc",
            passed=all(sql == dbc for sql, dbc in paired.values()),
            expected="item_template 的 class/subclass/Material 与 Item.dbc 行一致",
            actual=paired,
            message="item_template 与 Item.dbc 的 class / subclass / Material 必须一致"
            "（背包道具口径）",
        ),
    ]


def _channel_check(sql_plan: dict[str, Any]) -> ValidationResult:
    """校验 4：drop 与 vendor 至少一个；两者同时给只警告（单渠道，与坐骑同口径）。"""
    has_loot = any(
        table.get("name") in LOOT_TABLES and table.get("records")
        for table in sql_plan.get("tables", [])
    )
    has_vendor = find_sql_record(sql_plan, SqlTable.NPC_VENDOR) is not None
    if has_loot and has_vendor:
        return ValidationResult(
            name="costume_channel_single_source",
            passed=False,
            expected="drop 与 vendor 二选一",
            actual="掉落与商人货架同时配置",
            message="同时挂掉落与商人货架；单渠道口径下请确认是否确需双渠道",
            severity="warning",
        )
    channel = "drop" if has_loot else "vendor" if has_vendor else None
    return ValidationResult(
        name="costume_channel_present",
        passed=channel is not None,
        expected="drop 或 vendor 至少一个",
        actual=channel,
        message="变装必须有获取渠道：掉落（drop）或商人货架（vendor）",
    )


def _display_check(resource: Costume) -> ValidationResult:
    """校验 5：形态 display_id 在源 CreatureDisplayInfo.dbc 存在；自定义模型还须指向 CMD。"""
    display_id = resource.costume.display_id
    record = record_by_id(wow_dbc_dir() / CREATURE_DISPLAY_INFO.name, display_id)
    if not resource.has_model:
        return ValidationResult(
            name="costume_display_exists",
            passed=record is not None,
            expected="原生 display 在 CreatureDisplayInfo.dbc 存在",
            actual=display_id,
            message="原生形态的 display_id 必须是客户端自带的 CreatureDisplayInfo 行",
        )
    model_id = record.get("ModelID") if record else None
    return ValidationResult(
        name="costume_display_model_link",
        passed=record is not None and model_id == resource.dbc.creature_model_data.id,
        expected=resource.dbc.creature_model_data.id,
        actual={"exists": record is not None, "ModelID": model_id},
        message="自定义模型的 CreatureDisplayInfo 行必须已落源 DBC，且 ModelID 指向该资源的 CMD",
    )


def _model_dir_check(resource: Costume) -> ValidationResult:
    """校验 6：自带模型的款，model_folder 必须在 sources/<asset_root>/ 下存在。"""
    if not resource.has_model:
        return ValidationResult(
            name="costume_model_dir_exists",
            passed=True,
            expected="原生 display 款无需模型目录",
            actual=None,
            message="原生 display 款不打包模型资产",
        )
    model_dir = resolve_resource_dir(
        resource.resource_type, resource.model_folder or "", resource.asset_root
    )
    return ValidationResult(
        name="costume_model_dir_exists",
        passed=model_dir.is_dir(),
        expected=str(model_dir),
        actual=model_dir.is_dir(),
        message="自带模型的变装：model_folder 必须存在于 sources/<asset_root>/ 下",
    )
