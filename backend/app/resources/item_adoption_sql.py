"""物品建档（adopt-item）的测试库 SQL 查询构建与输出解析（docs/arch/09 §五）。

item_template 行、容器内容物、掉落 / 商人 / 任务奖励槽引用 → Pydantic 模型；
纯函数，SQL 由 ``app.cli.item_adopt`` 经 ``db_applier.mysql`` 执行。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.schemas.item import (
    LootAcquisition,
    LootContent,
    QuestRewardAcquisition,
    VendorAcquisition,
)
from app.schemas.sql import ItemTemplate

# item_template 读取列 → ItemTemplate 字段名（通用列全集，class 为别名列）
ITEM_TEMPLATE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("entry", "entry"),
    ("name", "name"),
    ("class", "class_"),
    ("subclass", "subclass"),
    ("displayid", "displayid"),
    ("spellid_1", "spellid_1"),
    ("spelltrigger_1", "spelltrigger_1"),
    ("spellcharges_1", "spellcharges_1"),
    ("spellppmRate_1", "spellppmRate_1"),
    ("spellcooldown_1", "spellcooldown_1"),
    ("spellcategory_1", "spellcategory_1"),
    ("spellcategorycooldown_1", "spellcategorycooldown_1"),
    ("spellid_2", "spellid_2"),
    ("spelltrigger_2", "spelltrigger_2"),
    ("spellcharges_2", "spellcharges_2"),
    ("spellppmRate_2", "spellppmRate_2"),
    ("spellcooldown_2", "spellcooldown_2"),
    ("spellcategory_2", "spellcategory_2"),
    ("spellcategorycooldown_2", "spellcategorycooldown_2"),
    ("Quality", "Quality"),
    ("AllowableClass", "AllowableClass"),
    ("AllowableRace", "AllowableRace"),
    ("BuyCount", "BuyCount"),
    ("BuyPrice", "BuyPrice"),
    ("SellPrice", "SellPrice"),
    ("InventoryType", "InventoryType"),
    ("ItemLevel", "ItemLevel"),
    ("RequiredLevel", "RequiredLevel"),
    ("RequiredSkill", "RequiredSkill"),
    ("RequiredSkillRank", "RequiredSkillRank"),
    ("bonding", "bonding"),
    ("Flags", "Flags"),
    ("Material", "Material"),
    ("sheath", "sheath"),
    ("stackable", "stackable"),
    ("maxcount", "maxcount"),
    ("description", "description"),
    ("delay", "delay"),
    ("holy_res", "holy_res"),
    ("fire_res", "fire_res"),
    ("nature_res", "nature_res"),
    ("frost_res", "frost_res"),
    ("shadow_res", "shadow_res"),
    ("arcane_res", "arcane_res"),
    ("SoundOverrideSubclass", "sound_override_subclass"),
    ("FlagsExtra", "flags_extra"),
    ("BagFamily", "bag_family"),
    ("ContainerSlots", "container_slots"),
    ("VerifiedBuild", "VerifiedBuild"),
)

_TEXT_TEMPLATE_FIELDS = frozenset({"name", "description"})

# 掉落渠道来源 → 掉落表
LOOT_TABLES: tuple[tuple[str, str], ...] = (
    ("creature", "creature_loot_template"),
    ("gameobject", "gameobject_loot_template"),
)
_ITEM_CONTENT_COLUMNS = ("Entry", "Item", "Chance", "MinCount", "MaxCount", "GroupId", "LootMode")
_LOOT_REF_COLUMNS = ("source", "Entry", "Item", "Chance", "MinCount", "MaxCount", "LootMode")
_VENDOR_COLUMNS = ("entry", "item", "maxcount", "incrtime", "ExtendedCost")
_QUEST_REF_COLUMNS = (
    "ID",
    "RewardItem1",
    "RewardAmount1",
    "RewardItem2",
    "RewardAmount2",
    "RewardItem3",
    "RewardAmount3",
    "RewardItem4",
    "RewardAmount4",
)


def _escape_tsv_cell(value: str) -> str:
    r"""把 mysql 批处理的单元格还原为原值（\t / \n / \r / \\ 转义）。"""
    out: list[str] = []
    index = 0
    while index < len(value):
        char = value[index]
        if char == "\\" and index + 1 < len(value):
            escaped = value[index + 1]
            out.append({"t": "\t", "n": "\n", "r": "\r"}.get(escaped, escaped))
            index += 2
            continue
        out.append(char)
        index += 1
    return "".join(out)


def parse_rows(output: str, columns: Sequence[str]) -> list[dict[str, str | None]]:
    """解析 ``mysql -N -B`` 的 TSV 输出为字典列表；``NULL`` 记为 None。"""
    rows: list[dict[str, str | None]] = []
    for line in output.splitlines():
        if not line:
            continue
        cells = line.split("\t")
        row: dict[str, str | None] = {}
        for index, column in enumerate(columns):
            raw = cells[index] if index < len(cells) else None
            row[column] = None if raw in (None, "NULL") else _escape_tsv_cell(raw)
        rows.append(row)
    return rows


def _num(row: Mapping[str, str | None], key: str) -> int:
    raw = row.get(key)
    return int(raw) if raw is not None else 0


def _float(row: Mapping[str, str | None], key: str) -> float:
    raw = row.get(key)
    return float(raw) if raw is not None else 0.0


# -- SQL 语句（CLI 经 db_applier.mysql 执行） ----------------------------------


def sql_item_template(entry: int) -> str:
    """取 item_template 一行（全列映射见 ITEM_TEMPLATE_COLUMNS）。"""
    columns = ",".join(f"`{column}`" for column, _ in ITEM_TEMPLATE_COLUMNS)
    return f"SELECT {columns} FROM `item_template` WHERE `entry` = {int(entry)};"


def sql_item_contents(entry: int) -> str:
    """取本物品作为容器时的内容物（item_loot_template.Entry = 物品）。"""
    return (
        "SELECT `Entry`,`Item`,`Chance`,`MinCount`,`MaxCount`,`GroupId`,`LootMode` "
        f"FROM `item_loot_template` WHERE `Entry` = {int(entry)} ORDER BY `Item`;"
    )


def sql_loot_refs(entry: int) -> str:
    """取生物 / 游戏对象掉落表里掉落本物品的行（source 列为来源表标识）。"""
    parts = [
        f"SELECT '{source}' AS `source`,`Entry`,`Item`,`Chance`,`MinCount`,`MaxCount`,`LootMode` "
        f"FROM `{table}` WHERE `Item` = {int(entry)}"
        for source, table in LOOT_TABLES
    ]
    return " UNION ALL ".join(parts) + " ORDER BY `source`,`Entry`;"


def sql_vendor_refs(entry: int) -> str:
    """取商人物品货架里售卖本物品的行。"""
    return (
        "SELECT `entry`,`item`,`maxcount`,`incrtime`,`ExtendedCost` "
        f"FROM `npc_vendor` WHERE `item` = {int(entry)} ORDER BY `entry`;"
    )


def sql_quest_refs(entry: int) -> str:
    """取 4 个奖励槽里挂有本物品的任务行。"""
    match = " OR ".join(f"`RewardItem{slot}` = {int(entry)}" for slot in range(1, 5))
    columns = ",".join(
        part for slot in range(1, 5) for part in (f"`RewardItem{slot}`", f"`RewardAmount{slot}`")
    )
    return f"SELECT `ID`,{columns} FROM `quest_template` WHERE {match} ORDER BY `ID`;"


# -- 行 → 模型 ----------------------------------------------------------------


def item_template_from_row(row: Mapping[str, str | None]) -> ItemTemplate:
    """把 item_template 一行映射为 ItemTemplate（显式字段全部进 model_fields_set）。"""
    fields: dict[str, Any] = {}
    for column, field in ITEM_TEMPLATE_COLUMNS:
        raw = row.get(column)
        if raw is None:
            if field == "description":
                fields[field] = ""
            continue
        fields[field] = raw if field in _TEXT_TEMPLATE_FIELDS else int(raw)
    return ItemTemplate(**fields)


def parse_item_template(output: str) -> ItemTemplate | None:
    """解析 item_template 查询输出；无行返回 None。"""
    columns = [column for column, _ in ITEM_TEMPLATE_COLUMNS]
    rows = parse_rows(output, columns)
    return item_template_from_row(rows[0]) if rows else None


def parse_contents(output: str) -> list[LootContent]:
    """解析 item_loot_template 输出为容器内容物列表。"""
    return [
        LootContent(
            item=_num(row, "Item"),
            chance=_float(row, "Chance"),
            min_count=_num(row, "MinCount"),
            max_count=_num(row, "MaxCount"),
            group_id=_num(row, "GroupId"),
            loot_mode=_num(row, "LootMode"),
        )
        for row in parse_rows(output, _ITEM_CONTENT_COLUMNS)
    ]


def parse_loot_refs(output: str) -> list[LootAcquisition]:
    """解析掉落引用行；Chance 百分比换算为 rate 小数。"""
    acquisitions: list[LootAcquisition] = []
    for row in parse_rows(output, _LOOT_REF_COLUMNS):
        source = row.get("source")
        acquisitions.append(
            LootAcquisition(
                channel="loot",
                source="gameobject" if source == "gameobject" else "creature",
                entry=_num(row, "Entry"),
                rate=round(_float(row, "Chance") / 100.0, 6),
                min_count=_num(row, "MinCount"),
                max_count=_num(row, "MaxCount"),
                loot_mode=_num(row, "LootMode"),
            )
        )
    return acquisitions


def parse_vendor_refs(output: str) -> list[VendorAcquisition]:
    """解析 npc_vendor 引用行。"""
    return [
        VendorAcquisition(
            channel="vendor",
            npc_entry=_num(row, "entry"),
            extended_cost=_num(row, "ExtendedCost"),
            maxcount=_num(row, "maxcount"),
            incrtime=_num(row, "incrtime"),
        )
        for row in parse_rows(output, _VENDOR_COLUMNS)
    ]


def parse_quest_refs(output: str, entry: int) -> list[QuestRewardAcquisition]:
    """解析任务奖励槽引用（RewardItem{1..4} == entry 的槽）。"""
    acquisitions: list[QuestRewardAcquisition] = []
    for row in parse_rows(output, _QUEST_REF_COLUMNS):
        for slot in range(1, 5):
            if _num(row, f"RewardItem{slot}") != entry:
                continue
            acquisitions.append(
                QuestRewardAcquisition(
                    channel="quest_reward",
                    quest_id=_num(row, "ID"),
                    slot=slot,
                    count=_num(row, f"RewardAmount{slot}"),
                )
            )
    return acquisitions
