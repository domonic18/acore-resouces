"""DBC 表注册表：补丁涉及的 DBC 表的单一事实来源。

表名、自定义段修剪下界、发布批次必需打包集合、载具表家族都从这里取；
新增表只改本模块与导出计划，不再在修剪 / 打包 / 审计 / 闭包各处分别登记。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.dbc.constants import CUSTOM_ITEM_MIN_ENTRY


@dataclass(frozen=True)
class DbcTableSpec:
    """单个 DBC 表的静态属性。

    Attributes:
        name: DBC 文件名（如 ``Item.dbc``）。
        prune_min_id: 自定义段 ID 下界；None 表示该表永不修剪。
        required_in_patch: 发布批次是否无条件打包。
    """

    name: str
    prune_min_id: int | None = None
    required_in_patch: bool = False


# 官方最大 ID：CMD 4056 / CDI 32754 / Spell 79404 / Item 56806 /
# Vehicle 774 / VehicleSeat 7770；下界以下全是官方行，永不修剪。
CREATURE_MODEL_DATA = DbcTableSpec(
    "CreatureModelData.dbc", prune_min_id=104000, required_in_patch=True
)
CREATURE_DISPLAY_INFO = DbcTableSpec(
    "CreatureDisplayInfo.dbc", prune_min_id=140000, required_in_patch=True
)
SPELL = DbcTableSpec("Spell.dbc", prune_min_id=80000, required_in_patch=True)
ITEM = DbcTableSpec("Item.dbc", prune_min_id=CUSTOM_ITEM_MIN_ENTRY, required_in_patch=True)
ITEM_EXTENDED_COST = DbcTableSpec("ItemExtendedCost.dbc", required_in_patch=True)
# 全局覆盖表：无自定义行、不修剪，只为把 wow-dbc 里改动的官方行发给客户端
# （ID26 奥妮克希亚 10 人版；patch-5 铺底带的是 40 人版，必须由合并结果覆盖）
MAP_DIFFICULTY = DbcTableSpec("MapDifficulty.dbc", required_in_patch=True)
VEHICLE = DbcTableSpec("Vehicle.dbc", prune_min_id=90000)
VEHICLE_SEAT = DbcTableSpec("VehicleSeat.dbc", prune_min_id=90000)
VEHICLE_UI_INDICATOR = DbcTableSpec("VehicleUIIndicator.dbc")
VEHICLE_UI_IND_SEAT = DbcTableSpec("VehicleUIIndSeat.dbc")

DBC_TABLES: dict[str, DbcTableSpec] = {
    spec.name: spec
    for spec in (
        CREATURE_MODEL_DATA,
        CREATURE_DISPLAY_INFO,
        SPELL,
        ITEM,
        ITEM_EXTENDED_COST,
        MAP_DIFFICULTY,
        VEHICLE,
        VEHICLE_SEAT,
        VEHICLE_UI_INDICATOR,
        VEHICLE_UI_IND_SEAT,
    )
}

# 不在 PRUNE_MIN_IDS 里的表（ItemExtendedCost 等共享表）永不修剪。
PRUNE_MIN_IDS: dict[str, int] = {
    name: spec.prune_min_id for name, spec in DBC_TABLES.items() if spec.prune_min_id is not None
}

REQUIRED_DBC_FILES: list[str] = [
    spec.name for spec in DBC_TABLES.values() if spec.required_in_patch
]

# 载具四表必须同源配套发送（见 _mpq 的挂件上车除零崩溃说明）：任一张需要
# 发送时整套都发。
VEHICLE_DBC_FAMILY: tuple[str, ...] = (
    VEHICLE.name,
    VEHICLE_SEAT.name,
    VEHICLE_UI_INDICATOR.name,
    VEHICLE_UI_IND_SEAT.name,
)
