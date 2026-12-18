"""补丁域常量：发布槽位编号与 SQL 表名。

补丁文件命名（``patch-zhCN-N.mpq`` 的前缀 / glob）在 ``app.core.paths``；
自定义物品边界 ``CUSTOM_ITEM_MIN_ENTRY`` 在 ``app.dbc.constants``。
"""

from __future__ import annotations

from enum import StrEnum

# 正式补丁统一编号（2026-12-13 定案）：5 号是我们 1 年前自制的旧补丁（玩家
# 客户端保留），6 号是唯一的正式槽位；7–9 虽在客户端加载名单内，但玩家残留的
# 高号包会压住后续重发的 6 号（「重下补丁仍崩」即此因），严禁再发。
PRODUCTION_PATCH_NUMBER = 6

# Wow.exe 12340 的 MPQ 加载名单是硬编码白名单，patch-zhCN-10 起静默不加载
# （2026-11-24 雷龙事故、2026-11-25 载具座位事故两次实锤）→ 编号硬上限 9。
MAX_LOADABLE_PATCH_NUMBER = 9


class SqlTable(StrEnum):
    """坐骑补丁 SQL 涉及的 AzerothCore world 库表。"""

    ITEM_TEMPLATE = "item_template"
    CREATURE_TEMPLATE = "creature_template"
    CREATURE_MODEL_INFO = "creature_model_info"
    CREATURE_TEMPLATE_MODEL = "creature_template_model"
    NPC_SPELLCLICK_SPELLS = "npc_spellclick_spells"
    VEHICLE_TEMPLATE_ACCESSORY = "vehicle_template_accessory"
    CREATURE_LOOT_TEMPLATE = "creature_loot_template"
    GAMEOBJECT_LOOT_TEMPLATE = "gameobject_loot_template"
    ITEM_LOOT_TEMPLATE = "item_loot_template"
