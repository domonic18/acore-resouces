"""补丁域常量：发布槽位编号与 SQL 表定位信息。

补丁文件命名（``patch-zhCN-N.mpq`` 的前缀 / glob）在 ``app.core.paths``；
自定义物品边界 ``CUSTOM_ITEM_MIN_ENTRY`` 在 ``app.dbc.constants``。
"""

from __future__ import annotations

from enum import StrEnum

from app.models.resource_registry import RESOURCE_SPECS

# 正式补丁统一编号（2026-12-29 改定）：5 号是唯一的正式槽位。旧 5 号（1 年前
# 自制的 MCC 全量包）的全量内容每次发版整包进 staging、DBC 行合并，产物以同名
# 5 号发布覆盖它——玩家只维护这一个槽位，不与自装的高号补丁（反和谐等）冲突。
# 6–9 虽在客户端加载名单内，但一旦发过高号，之后的 5 号更新在玩家机器上永远
# 不生效，publish 硬拒绝。
PRODUCTION_PATCH_NUMBER = 5

# Wow.exe 12340 的 MPQ 加载名单是硬编码白名单，patch-zhCN-10 起静默不加载
# （2026-11-24 雷龙事故、2026-11-25 载具座位事故两次实锤）→ 编号硬上限 9。
MAX_LOADABLE_PATCH_NUMBER = 9


class SqlTable(StrEnum):
    """补丁 SQL 涉及的 AzerothCore world 库表（坐骑四件套 + 变装两表 + loot 三表）。"""

    ITEM_TEMPLATE = "item_template"
    CREATURE_TEMPLATE = "creature_template"
    CREATURE_MODEL_INFO = "creature_model_info"
    CREATURE_TEMPLATE_MODEL = "creature_template_model"
    NPC_SPELLCLICK_SPELLS = "npc_spellclick_spells"
    VEHICLE_TEMPLATE_ACCESSORY = "vehicle_template_accessory"
    CREATURE_LOOT_TEMPLATE = "creature_loot_template"
    GAMEOBJECT_LOOT_TEMPLATE = "gameobject_loot_template"
    ITEM_LOOT_TEMPLATE = "item_loot_template"
    COSTUME = "costume"
    NPC_VENDOR = "npc_vendor"


# SQL 生成文案：子目录名 / 文件名后缀 / 标题标签按资源类型区分。
# mount 沿用历史「mounts/0001_x/0001_mount_add.sql」命名，不破坏幂等扫描。
SQL_TYPE_LABELS: dict[str, str] = {spec.type: spec.label for spec in RESOURCE_SPECS}


# loot 三表：自定义物品按 Item 整体删除，挂点变更不遗留旧行
LOOT_TABLES: tuple[str, ...] = (
    SqlTable.CREATURE_LOOT_TEMPLATE,
    SqlTable.GAMEOBJECT_LOOT_TEMPLATE,
    SqlTable.ITEM_LOOT_TEMPLATE,
)

# DELETE 定位列：单列主键表 → 主键列，复合主键表 → 键列组。未登记的表不猜列，
# 生成 SQL 时直接报错（按 `ID` 猜列会漏删旧行，重放 INSERT 会撞主键）
TABLE_PRIMARY_KEYS: dict[str, str] = {
    SqlTable.CREATURE_MODEL_INFO: "DisplayID",
    SqlTable.CREATURE_TEMPLATE: "entry",
    SqlTable.ITEM_TEMPLATE: "entry",
    SqlTable.COSTUME: "item_entry",
}
COMPOSITE_KEY_COLUMNS: dict[str, tuple[str, ...]] = {
    SqlTable.CREATURE_TEMPLATE_MODEL: ("CreatureID", "Idx"),
    SqlTable.NPC_SPELLCLICK_SPELLS: ("npc_entry", "spell_id"),
    SqlTable.VEHICLE_TEMPLATE_ACCESSORY: ("entry", "seat_id"),  # AC 主键为 (entry, seat_id)
    # 变装货架：AC 主键为 (entry, item, ExtendedCost)，这里只按 (entry, item) 删——
    # 同一商人同一物品只上一条，改币种/价格时旧行（不同 ExtendedCost）一并清掉
    SqlTable.NPC_VENDOR: ("entry", "item"),
}
