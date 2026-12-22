"""补丁导出模板常量：召唤法术模板、载具/座位默认值与掉落表映射。"""

from __future__ import annotations

import struct
from typing import Any

from app.models.resource_registry import types_where

# 掉落来源（DropInfo.source）→ AzerothCore 掉落表；新增来源必须在此登记，不再 else 兜底
LOOT_TABLE_BY_SOURCE: dict[str, str] = {
    "creature": "creature_loot_template",
    "gameobject": "gameobject_loot_template",
}

# 坐骑召唤法术模板，逐字段核对自 live Spell.dbc 中 MCC 已部署的 127 条
# 自定义法术（2026-09-02）。仅覆盖因坐骑类型而异的字段，
# 全类型共同字段见 SPELL_COMMON_FIELDS。
# 关键语义：
# - 挂载的生物来自 Effect_1/Aura 78(MOUNTED) 的 EffectMiscValue_1（creature_template.entry），
#   显示模型由该生物记录决定，法术本身不携带 display id；
# - 速度百分比放在 EffectBasePoints_2（配合 EffectDieSides_2=1），不是 EffectMechanic；
# - 名称/描述写 deDE 列（MCC 全部数据如此，zhCN 列恒为空），Name_Lang_Mask 固定 16712190。
SPELL_COMMON_FIELDS: dict[str, Any] = {
    "Mechanic": 21,
    "Attributes": 269844752,
    "AttributesExC": 536870912,
    "AttributesExF": 131072,
    "CastingTimeIndex": 16,
    "DurationIndex": 21,
    "RangeIndex": 1,
    "InterruptFlags": 31,
    "ProcChance": 101,
    "SpellLevel": 1,
    "EquippedItemClass": -1,
    "ImplicitTargetA_1": 1,
    "Effect_1": 6,
    "EffectAura_1": 78,
    "Effect_2": 6,
    "ImplicitTargetA_2": 1,
    "EffectDieSides_2": 1,
    "EffectChainAmplitude_1": 1.0,
    "EffectChainAmplitude_2": 1.0,
    "EffectChainAmplitude_3": 1.0,
    "SchoolMask": 1,
    "Name_Lang_Mask": 16712190,
    "Description_Lang_Mask": 16712190,
}

# 光环提示文本与语言位掩码（水上与飞行同为 16712188，陆地 16712190）
SPELL_AURA_DESCRIPTIONS: dict[str, tuple[str, int]] = {
    "陆地坐骑": ("速度提高$s2%。", 16712190),
    "飞行坐骑": ("飞行速度提高$s2%。", 16712188),
    "水上坐骑": ("游泳速度提高$s2%。", 16712190),
}

SPELL_TYPE_TEMPLATES: dict[str, dict[str, Any]] = {
    "陆地坐骑": {
        "EquippedItemSubclass": 1,
        "NameSubtext_Lang_Mask": 16712190,
        "SpellVisualID_1": 5160,
        "EffectAura_2": 32,
        "EffectBasePoints_2": 99,
    },
    "飞行坐骑": {
        "Attributes": 269844496,
        "AttributesExD": 67108864,
        "AuraInterruptFlags": 128,
        "StartRecoveryCategory": 133,
        "NameSubtext_Lang_Mask": 16712188,
        "SpellVisualID_1": 7644,
        "EffectAura_2": 207,
        "EffectBasePoints_2": 279,
        "EffectBonusCoefficient_2": 1.0,
        "Effect_3": 6,
        "ImplicitTargetA_3": 1,
        "EffectAura_3": 32,
        "EffectBasePoints_3": 99,
        "EffectDieSides_3": 1,
        "EffectBonusCoefficient_3": 1.0,
    },
    "水上坐骑": {
        "ExcludeCasterAuraSpell": 44521,
        "NameSubtext_Lang_Mask": 16712188,
        "SpellVisualID_1": 5160,
        "EffectBasePoints_1": -1,
        "EffectDieSides_1": 1,
        "EffectAura_2": 58,
        "EffectBasePoints_2": 59,
        "EffectBasePoints_3": -1,
        "EffectDieSides_3": 1,
    },
}

# 描述为空时的按类型自动生成文本（量词取最常见写法）
SPELL_DESCRIPTION_FALLBACKS: dict[str, str] = {
    "陆地坐骑": "这是一种速度非常快的坐骑。",
    "飞行坐骑": "只能在外域或诺森德召唤这种坐骑。",
    "水上坐骑": "这种坐骑在陆地上行动不是很快，但是在水里就大不一样了！",
}

# 宠物召唤法术模板：取基线 Spell.dbc 官方观赏宠物召唤法术族
# （Effect_1=28 + EffectMiscValueB_1=41，共 206 条）众数字段，参考样本 61991（小鹿）。
# 与坐骑法术结构完全不同：不做任何光环叠加，召唤目标由 EffectMiscValue_1
# 挂 creature_template.entry（与坐骑约定一致）；SpellVisualID_1 各宠物各异，
# 取 61991 的 353 作缺省，YAML spell_visual_id 可覆盖。
PET_SPELL_TEMPLATE: dict[str, Any] = {
    "Attributes": 262416,
    "CastingTimeIndex": 1,
    "DurationIndex": 21,
    "RangeIndex": 1,
    "InterruptFlags": 31,
    "ProcChance": 101,
    "StartRecoveryCategory": 133,
    "StartRecoveryTime": 1500,
    "EquippedItemClass": -1,
    "Effect_1": 28,  # SPELL_EFFECT_SUMMON_PET（观赏宠物召唤）
    "EffectDieSides_1": 1,
    "EffectAmplitude_1": 1000.0,
    "ImplicitTargetA_1": 32,
    "EffectMiscValueB_1": 41,
    "EffectChainAmplitude_1": 1.0,
    "EffectChainAmplitude_2": 1.0,
    "EffectChainAmplitude_3": 1.0,
    "SchoolMask": 1,
    "SpellVisualID_1": 353,
    "Name_Lang_Mask": 16712190,
    "Description_Lang_Mask": 16712190,
    "NameSubtext_Lang_Mask": 16712188,
    "AuraDescription_Lang_Mask": 16712188,
}

# 补丁任务支持的资源类型；npc 无召唤法术/物品链，不支持（变装走 Item.dbc + 模块 costume 表）。
SUPPORTED_PATCH_RESOURCE_TYPES: tuple[str, ...] = types_where("supports_patch")
# 补丁预览可查看的类型：物品在导入器建档后即可预检（构建任务待发布链接线 Phase 3 接入）。
PREVIEW_RESOURCE_TYPES: tuple[str, ...] = types_where("supports_patch_preview")

# 速度百分比覆盖：YAML 字段 → 光环类型，写入对应效果槽位的 EffectBasePoints（值 - 1）
SPELL_SPEED_AURA_FIELDS: dict[str, int] = {
    "speed": 32,  # SPELL_AURA_MOD_INCREASE_SPEED 移动速度
    "flight_speed": 207,  # SPELL_AURA_MOD_INCREASE_FLIGHT_SPEED 飞行速度
    "swim_speed": 58,  # SPELL_AURA_MOD_INCREASE_SWIM_SPEED 游泳速度
}

# 特性第三效果组（工作流 03/04）：special_features 触发，追加到模板效果槽位 3。
# 水面行走取官方 546 实测写法，光环无数值故 BasePoints 恒 -1，DieSides 等保持 0；
# 水下骑乘默认 +60%，swim_speed 覆盖机制随后按光环定位写入实际值。
WATER_WALK_EFFECT_FIELDS: dict[str, Any] = {
    "Effect_3": 6,
    "ImplicitTargetA_3": 1,
    "EffectAura_3": 104,  # SPELL_AURA_WATER_WALK
    "EffectBasePoints_3": -1,
}
SWIM_SPEED_EFFECT_FIELDS: dict[str, Any] = {
    "Effect_3": 6,
    "ImplicitTargetA_3": 1,
    "EffectAura_3": 58,  # SPELL_AURA_MOD_INCREASE_SWIM_SPEED
    "EffectBasePoints_3": 59,
}

# 多人骑乘：自建 Vehicle.dbc 记录的字段默认值取官方 312（三人货车）实测；
# 未列出的字段由 wow_dbc_tool.add 补零；SeatID_1..N 由 seat_ids 逐个填入。
CUSTOM_VEHICLE_FIELD_DEFAULTS: dict[str, Any] = {
    "Flags": 1073741824,
    "TurnSpeed": 3.1419999599,
    "PitchSpeed": 3.1419999599,
    "CameraFadeDistScalarMin": 1.0,
    "CameraFadeDistScalarMax": 1.5,
    "VehicleUIIndicatorID": 225,
}

# 自建 VehicleSeat.dbc 记录的字段默认值取原版 2764（官方 312 的乘客位）实测；
# 只改 ID / AttachmentID / 三个偏移，其余沿用。
CUSTOM_VEHICLE_SEAT_DEFAULTS: dict[str, Any] = {
    # m_flags 列被 wow-dbc-tool schema 误标为 float（Field_3_3_5_12213_001），
    # 按位写入官方 2764 的 0xDE00800B（含 CAN_ENTER_OR_EXIT，缺它 AC 不认座位）；
    # 不填会被 add 补零，乘客将无法上座。
    "Field_3_3_5_12213_001": struct.unpack("<f", struct.pack("<I", 0xDE00800B))[0],
    "EnterSpeed": 10.0,
    "EnterGravity": 19.29,
    "EnterMinDuration": 0.6,
    "EnterMaxDuration": 1.0,
    "EnterMinArcHeight": 1.5,
    "EnterMaxArcHeight": 4.0,
    "EnterAnimStart": 37,
    "EnterAnimLoop": 38,
    "RideAnimStart": -1,
    "RideAnimLoop": 91,
    "RideUpperAnimStart": 128,
    "RideUpperAnimLoop": 123,
    "ExitSpeed": 10.0,
    "ExitGravity": 19.29,
    "ExitMinDuration": 0.6,
    "ExitMaxDuration": 2.0,
    "ExitMinArcHeight": 1.5,
    "ExitMaxArcHeight": 2.0,
    "ExitAnimStart": 37,
    "ExitAnimLoop": 38,
    "ExitAnimEnd": 39,
    "PassengerAttachmentID": -1,
    "VehicleEnterAnim": 226,
    "VehicleExitAnim": 107,
    "VehicleRideAnimLoop": 158,
    "Field_3_3_5_12213_034": 1,
    "VehicleExitAnimBone": 1,
    "VehicleEnterAnimBone": 1,
    "Field_3_3_5_12213_043": 2.000011444091797,
    "VehicleAbilityDisplay": 1,
}
