"""AzerothCore SQL 补丁计划生成。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.patches.constants import SqlTable
from app.patches.exporter.templates import LOOT_TABLE_BY_SOURCE
from app.schemas.patch import SqlPlan, SqlPlanTable
from app.schemas.resource import Costume, Item, Mount, Pet, Resource
from app.schemas.vehicle import VehicleConfig


def build_sql_plan(resource: Resource) -> SqlPlan:
    """按资源类型分派 SQL 补丁计划。

    mount/pet 共用：creature_model_info / creature_template / item_template /
    creature_template_model / 掉落表按资源现场生成；载具相关两表
    （npc_spellclick_spells / vehicle_template_accessory）仅坐骑配置了
    vehicle 时生成。

    costume：item_template + costume 表 + 来源行（掉落 loot 表或 npc_vendor）；
    没有服务端生物， creature_* 四表都不生成。

    item：item_template + 掉落表。

    Raises:
        ValueError: 资源类型没有 SQL 计划生成器（如 npc）。
    """
    builder = _SQL_TABLE_BUILDERS.get(resource.resource_type)
    if builder is None:
        raise ValueError(f"SQL 计划不支持资源类型：{resource.resource_type}")
    return SqlPlan(
        target_database="acore_world",
        output_sql_file="output/db_patch.sql",
        tables=[table for table in builder(resource) if table is not None],
    )


def _creature_tables(
    resource: Resource, vehicle: VehicleConfig | None
) -> list[SqlPlanTable | None]:
    """坐骑 / 宠物共用的生物表与物品、掉落表清单。"""
    return [
        _creature_model_info_table(resource),
        _creature_template_table(resource, vehicle),
        _item_template_table(resource),
        _creature_template_model_table(resource),
        _spellclick_table(resource, vehicle),
        _accessory_table(resource, vehicle),
        *_loot_tables(resource),
    ]


def _mount_tables(mount: Mount) -> list[SqlPlanTable | None]:
    """坐骑：生物表 + 物品 / 掉落 + 配置了 vehicle 时的载具关联两表。"""
    return _creature_tables(mount, mount.vehicle)


def _pet_tables(pet: Pet) -> list[SqlPlanTable | None]:
    """宠物：与坐骑共用生物表，无载具配置。"""
    return _creature_tables(pet, None)


def _costume_tables(costume: Costume) -> list[SqlPlanTable | None]:
    """变装：物品 + costume 表 + 来源行（掉落或商人）。"""
    return [
        _item_template_table(costume),
        _costume_table(costume),
        _vendor_table(costume),
        *_loot_tables(costume),
    ]


def _item_tables(item: Item) -> list[SqlPlanTable | None]:
    """物品：item_template + 掉落表。"""
    return [_item_template_table(item), *_loot_tables(item)]


_SQL_TABLE_BUILDERS: dict[str, Callable[[Any], list[SqlPlanTable | None]]] = {
    "mount": _mount_tables,
    "pet": _pet_tables,
    "costume": _costume_tables,
    "item": _item_tables,
}


def _creature_model_info_table(resource: Resource) -> SqlPlanTable | None:
    """creature_model_info 行。"""
    cmi = resource.db.creature_model_info.model_dump(exclude_none=True)
    if not (cmi and cmi.get("display_id")):
        return None
    return SqlPlanTable(
        name=SqlTable.CREATURE_MODEL_INFO,
        operation="insert",
        records=[
            {
                "DisplayID": int(cmi["display_id"]),
                "BoundingRadius": float(cmi.get("bounding_radius", 0.0)),
                "CombatReach": float(cmi.get("combat_reach", 0.0)),
                "Gender": int(cmi.get("gender", 2)),
                "DisplayID_Other_Gender": int(cmi.get("display_id_other_gender", 0)),
            }
        ],
    )


def _creature_template_table(
    resource: Resource, vehicle: VehicleConfig | None
) -> SqlPlanTable | None:
    """creature_template 行；多人骑乘时 vehicle 块是载具配置的显式真相源，覆盖 VehicleId。"""
    ct = resource.db.creature_template.model_dump(exclude_none=True)
    if not (ct and ct.get("entry")):
        return None
    # 保持 entry 在首位，便于阅读；其余字段顺序由 YAML 决定。
    ct_record: dict[str, Any] = {"entry": int(ct["entry"])}
    for key, value in ct.items():
        if key == "entry":
            continue
        ct_record[key] = value
    if vehicle:
        ct_record["VehicleId"] = int(vehicle.vehicle_id)
    return SqlPlanTable(
        name=SqlTable.CREATURE_TEMPLATE,
        operation="insert",
        records=[ct_record],
    )


def _item_template_table(resource: Resource) -> SqlPlanTable | None:
    """item_template 行；spellid_2 默认从 dbc.spell.id 推导，YAML 显式值优先。"""
    it_full = resource.db.item_template.model_dump(by_alias=True, exclude_none=False)
    if not (it_full and it_full.get("entry")):
        return None
    spell_id = resource.dbc.spell.id or None
    if spell_id and not it_full.get("spellid_2"):
        it_full["spellid_2"] = int(spell_id)
    # entry 置首，过滤 None 字段
    it_record: dict[str, Any] = {"entry": int(it_full["entry"])}
    for key, value in it_full.items():
        if key == "entry":
            continue
        if value is None:
            continue
        it_record[key] = value
    return SqlPlanTable(
        name=SqlTable.ITEM_TEMPLATE,
        operation="insert",
        records=[it_record],
    )


def _costume_table(resource: Costume) -> SqlPlanTable | None:
    """变装 costume 表行；item_entry 取 item_template.entry（同一文件插入的物品行）。"""
    item_entry = resource.db.item_template.entry
    if not item_entry:
        return None
    params = resource.costume
    return SqlPlanTable(
        name=SqlTable.COSTUME,
        operation="insert",
        records=[
            {
                "item_entry": int(item_entry),
                "display_id": int(params.display_id),
                "sound_id": int(params.sound_id),
                "scale": float(params.scale),
                "duration": int(params.duration),
                "cooldown": int(params.cooldown),
            }
        ],
    )


def _vendor_table(resource: Costume) -> SqlPlanTable | None:
    """npc_vendor 行：slot / maxcount / incrtime 为 0；ExtendedCost 省略 = 0 金币直售。"""
    vendor = resource.vendor
    item_entry = resource.db.item_template.entry
    if not (vendor and item_entry):
        return None
    return SqlPlanTable(
        name=SqlTable.NPC_VENDOR,
        operation="insert",
        records=[
            {
                "entry": int(vendor.npc_entry),
                "slot": 0,
                "item": int(item_entry),
                "maxcount": 0,
                "incrtime": 0,
                "ExtendedCost": int(vendor.extended_cost or 0),
                "VerifiedBuild": 0,
            }
        ],
    )


def _creature_template_model_table(resource: Resource) -> SqlPlanTable | None:
    """creature_template_model 行。

    CreatureID 与 creature_template.entry 一一对应，单显示模型固定 Idx=0；
    DisplayScale/Probability=1.0，VerifiedBuild=0。
    """
    ct_entry = resource.db.creature_template.entry
    cdi_id = resource.dbc.creature_display_info.id
    if not (ct_entry and cdi_id):
        return None
    return SqlPlanTable(
        name=SqlTable.CREATURE_TEMPLATE_MODEL,
        operation="insert",
        records=[
            {
                "CreatureID": int(ct_entry),
                "Idx": 0,
                "CreatureDisplayID": int(cdi_id),
                "DisplayScale": 1.0,
                "Probability": 1.0,
                "VerifiedBuild": 0,
            }
        ],
    )


def _spellclick_table(resource: Resource, vehicle: VehicleConfig | None) -> SqlPlanTable | None:
    """npc_spellclick_spells 行：乘客登载入口（aura 236 CONTROL_VEHICLE）。"""
    ct_entry = resource.db.creature_template.entry
    if not (vehicle and ct_entry):
        return None
    return SqlPlanTable(
        name=SqlTable.NPC_SPELLCLICK_SPELLS,
        operation="insert",
        records=[
            {
                "npc_entry": int(ct_entry),
                "spell_id": int(vehicle.spellclick_spell_id),
                "cast_flags": 1,
                "user_type": 0,
            }
        ],
    )


def _accessory_table(resource: Resource, vehicle: VehicleConfig | None) -> SqlPlanTable | None:
    """vehicle_template_accessory 行：可选挂件（商贩/拍卖师等）。"""
    ct_entry = resource.db.creature_template.entry
    if not (vehicle and vehicle.accessories and ct_entry):
        return None
    npc_entry = int(ct_entry)
    return SqlPlanTable(
        name=SqlTable.VEHICLE_TEMPLATE_ACCESSORY,
        operation="insert",
        records=[
            {
                "entry": npc_entry,
                "accessory_entry": int(acc.accessory_entry),
                "seat_id": int(acc.seat_id),
                "minion": int(acc.minion),
                "description": "",
                "summontype": int(acc.summontype),
                "summontimer": int(acc.summontimer),
            }
            for acc in vehicle.accessories
        ],
    )


def _loot_tables(resource: Resource) -> list[SqlPlanTable]:
    """掉率表行（creature/gameobject_loot_template）。

    主挂点与 ``additional`` 追加挂点各出一行（同一 Boss 多难度 entry 各挂一条），
    按来源表归组进同一 SqlPlanTable 的 records；没有 entry 的挂点跳过。
    DropInfo.rate 为小数表示（0.01 = 1%），而 *_loot_template.Chance
    字段是 0-100 的百分比（参考 LootMgr.cpp:318 _chance >= 100.0f 视为必掉），
    因此生成 SQL 时需把 rate 乘以 100；round 消除浮点噪声（如 0.035*100）。
    """
    drop = resource.drop
    it_full = resource.db.item_template.model_dump(by_alias=True, exclude_none=False)
    if not (it_full and it_full.get("entry")):
        return []
    item_entry = int(it_full["entry"])
    grouped: dict[str, list[dict[str, Any]]] = {}
    for spot in (drop, *drop.additional):
        if not spot.entry:
            continue
        try:
            loot_table = LOOT_TABLE_BY_SOURCE[spot.source]
        except KeyError:
            raise ValueError(
                f"掉落来源 {spot.source!r} 没有登记掉落表（LOOT_TABLE_BY_SOURCE），拒绝生成 SQL"
            ) from None
        chance = round(spot.rate * 100.0, 4) if spot.rate is not None else 100.0
        grouped.setdefault(loot_table, []).append(
            {
                "Entry": int(spot.entry),
                "Item": item_entry,
                "Reference": 0,
                "Chance": chance,
                "QuestRequired": 0,
                "LootMode": 1,
                "GroupId": 0,
                "MinCount": 1,
                "MaxCount": 1,
            }
        )
    return [
        SqlPlanTable(name=loot_table, operation="insert", records=records)
        for loot_table, records in grouped.items()
    ]
