"""补丁任务元数据导出服务。

补丁任务目录仅包含轻量的 job.json（任务元数据与状态），
资源定义的唯一真相源始终是 data/resources/ 下的 YAML 文件；
DBC/SQL 计划由补丁构建阶段（mount_patch_builder）现场从真相源生成，
本模块只提供 build_dbc_plan / build_sql_plan / build_assets_json 三个纯函数。

同时提供补丁任务的查询和状态更新能力。
"""

from __future__ import annotations

import json
import re
import shutil
import struct
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.preview.asset_resolver import resolve_resource_assets
from app.schemas.patch import (
    DBCPlan,
    DBCPlanFile,
    DBCPlanOperation,
    PatchJobManifest,
    SQLPlan,
    SQLPlanTable,
)
from app.schemas.resource import Mount, Resource
from app.schemas.vehicle import OFFICIAL_MULTI_SEAT_VEHICLE_IDS
from app.services.asset_closure import compute_closure
from app.services.build_runner import BuildAlreadyRunningError, get_build_status
from app.services.patch_reports import find_batch_for_job
from app.services.resource_store import load_resource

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

# 补丁任务支持的资源类型；npc 无召唤法术/物品链，不支持。
SUPPORTED_PATCH_RESOURCE_TYPES: tuple[str, ...] = ("mount", "pet")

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


def _ensure_dir(path: Path) -> None:
    """确保目录存在。"""
    path.mkdir(parents=True, exist_ok=True)


def _write_json(path: Path, data: dict[str, Any]) -> None:
    """写入 JSON 文件。"""
    _ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _build_job_id(resource: Resource) -> str:
    """生成固定任务 ID，仅按资源类型与 ID 命名，避免重复目录。"""
    return f"{resource.resource_type}_{resource.id:04d}"


def _asset_file_to_dict(asset: Any) -> dict[str, str]:
    """将 AssetFile 转为字典。"""
    return {
        "name": asset.name,
        "relative_path": asset.relative_path,
        "file_type": asset.file_type,
    }


def build_assets_json(resource: Resource) -> dict[str, Any]:
    """生成 assets.json 内容。"""
    assets = resolve_resource_assets(resource)
    source_dir = (
        assets.resource_dir.relative_to(settings.project_root)
        if assets.resource_dir.exists()
        else None
    )
    closure = compute_closure(resource)

    return {
        "resource_type": resource.resource_type,
        "resource_id": resource.id,
        "model_folder": resource.model_folder,
        "source_dir": str(source_dir) if source_dir else None,
        "exists": assets.exists,
        "model_name": resource.dbc.creature_model_data.model_name,
        "texture_variations": [
            resource.dbc.creature_display_info.model_dump().get(f"texture_variation_{i}")
            for i in (1, 2, 3)
        ],
        "m2_files": [_asset_file_to_dict(f) for f in assets.m2_files],
        "blp_files": [_asset_file_to_dict(f) for f in assets.texture_files],
        "matched_textures": [_asset_file_to_dict(f) for f in assets.matched_textures],
        "image_files": [_asset_file_to_dict(f) for f in assets.image_files],
        "icon_files": [_asset_file_to_dict(f) for f in assets.icon_files],
        "anim_files": [_asset_file_to_dict(f) for f in assets.anim_files],
        # 客户端文件闭包：补丁只发这些（模型 → 皮肤 → 贴图 → 外部动画）。
        # 闭包解析不出来时 resolved=False，打包退回整目录复制（旧行为）。
        "closure_resolved": closure.model_file is not None,
        "client_files": [
            {
                "relative_path": str(item.source.relative_to(settings.project_root)),
                "mpq_path": item.mpq_path,
            }
            for item in closure.files
        ],
        "closure_missing": closure.missing,
        "closure_unused_missing": closure.unused_missing,
        "closure_excluded": closure.excluded,
    }


def build_dbc_plan(resource: Resource) -> DBCPlan:
    """根据资源生成 DBC 修改计划。

    mount/pet 共用：CreatureModelData / CreatureDisplayInfo / Spell / Item
    四块按资源现场生成；Spell 字段模板按资源类型选择（坐骑按 mount_type
    分模板并注入特性效果，宠物用官方观赏宠物族模板）；载具相关两块
    （Vehicle / VehicleSeat）仅坐骑配置了 vehicle 时生成。
    """
    mount = resource if isinstance(resource, Mount) else None
    # pet 无 mount_type；取「陆地坐骑」仅作 dict.get 的占位键，pet 分支不使用
    mount_type = (mount.mount_type or "陆地坐骑") if mount else "陆地坐骑"
    spell_template: dict[str, Any] = (
        SPELL_TYPE_TEMPLATES.get(mount_type, SPELL_TYPE_TEMPLATES["陆地坐骑"]).copy()
        if mount
        else {}
    )
    vehicle = mount.vehicle if mount else None

    plans: list[DBCPlanFile] = []

    # CreatureModelData.dbc
    cmd = resource.dbc.creature_model_data.model_dump(exclude_none=True)
    if cmd and cmd.get("id"):
        plans.append(
            DBCPlanFile(
                dbc_file="CreatureModelData.dbc",
                operations=[
                    DBCPlanOperation(
                        action="add",
                        record_id=int(cmd["id"]),
                        reason="新增模型数据",
                        fields={
                            "ID": int(cmd["id"]),
                            "Flags": int(cmd.get("flags", 0)),
                            "ModelName": str(cmd.get("model_name", "")),
                            "ModelScale": float(cmd.get("model_scale", 1.0)),
                            # MCC 自定义坐骑 126/126 实测常量（live 与基线一致）
                            "BloodID": 3,
                            "CollisionWidth": float(cmd.get("collision_width", 0.6111)),
                            "CollisionHeight": float(cmd.get("collision_height", 2.031)),
                            "MountHeight": float(cmd.get("mount_height", 0.0)),
                            "AttachedEffectScale": 1.0,
                        },
                    )
                ],
            )
        )

    # CreatureDisplayInfo.dbc
    cdi = resource.dbc.creature_display_info.model_dump(exclude_none=True)
    if cdi and cdi.get("id"):
        # 字段顺序与类型参考 CreatureDisplayInfo.schema.json
        cdi_fields: list[tuple[str, str, Any, Any]] = [
            ("ID", "id", int, 0),
            ("ModelID", "model_id", int, 0),
            ("SoundID", "sound_id", int, 0),
            ("ExtendedDisplayInfoID", "extra_display_information_id", int, 0),
            ("CreatureModelScale", "scale", float, 1.0),
            ("CreatureModelAlpha", "opacity", int, 255),
            ("TextureVariation_1", "texture_variation_1", str, ""),
            ("TextureVariation_2", "texture_variation_2", str, ""),
            ("TextureVariation_3", "texture_variation_3", str, ""),
            ("PortraitTextureName", "portrait_texture_name", str, ""),
            ("SizeClass", "size_class", int, 1),
            ("BloodID", "blood_id", int, 0),
            ("NPCSoundID", "npc_sound_id", int, 47),
            ("ParticleColorID", "particle_color_id", int, 0),
            ("CreatureGeosetData", "creature_geoset_data", int, 0),
            ("ObjectEffectPackageID", "object_effect_package_id", int, 0),
        ]
        fields: dict[str, Any] = {}
        for dbc_name, yaml_name, caster, default in cdi_fields:
            raw = cdi.get(yaml_name, default)
            if raw is None:
                raw = default
            try:
                fields[dbc_name] = caster(raw)
            except (ValueError, TypeError):
                fields[dbc_name] = default

        plans.append(
            DBCPlanFile(
                dbc_file="CreatureDisplayInfo.dbc",
                operations=[
                    DBCPlanOperation(
                        action="add",
                        record_id=int(cdi["id"]),
                        reason="新增显示信息",
                        fields=fields,
                    )
                ],
            )
        )

    # Spell.dbc：召唤法术挂载的生物来自 creature_template.entry（EffectMiscValue_1），
    # 因此缺少生物 entry 时不生成法术计划（校验层会另行提示不一致）。
    spell = resource.dbc.spell.model_dump(exclude_none=True)
    ct_entry = resource.db.creature_template.entry
    if spell and spell.get("id") and ct_entry:
        spell_name = str(spell.get("name") or resource.official_db.name or resource.model_folder)
        if mount is not None:
            # 特性第三效果组注入（水面行走/水下骑乘）。水上模板槽 2 已带游泳光环时
            # 无需追加（swim_speed 覆盖写槽 2）；地面双标签会争抢槽 3，显式报错。
            features = mount.special_features
            has_swim_aura = 58 in (
                spell_template.get("EffectAura_2"),
                spell_template.get("EffectAura_3"),
            )
            if "水面行走" in features and "水下骑乘" in features and not has_swim_aura:
                raise ValueError(f"坐骑 {resource.id} 同时标注水面行走与水下骑乘，第三效果槽位冲突")
            if "水面行走" in features:
                spell_template.update(WATER_WALK_EFFECT_FIELDS)
            if "水下骑乘" in features and not has_swim_aura:
                spell_template.update(SWIM_SPEED_EFFECT_FIELDS)
            aura_desc_text, aura_desc_mask = SPELL_AURA_DESCRIPTIONS.get(
                mount_type, SPELL_AURA_DESCRIPTIONS["陆地坐骑"]
            )
            description = str(spell.get("description", "")).strip()
            if not description:
                # 描述为空时按类型自动生成，与 MCC 已部署法术的文案结构一致
                fallback = SPELL_DESCRIPTION_FALLBACKS.get(
                    mount_type, SPELL_DESCRIPTION_FALLBACKS["陆地坐骑"]
                )
                description = f"召唤或解散一只可供骑乘的{spell_name}。{fallback}"
            spell_fields: dict[str, Any] = {
                "ID": int(spell["id"]),
                **SPELL_COMMON_FIELDS,
                **spell_template,
                "EffectMiscValue_1": int(ct_entry),
                # 缺 icon_id 静默取 0 是客户端除零雷区（见 DBC_ZERO_REF_FIELDS）
                "SpellIconID": int(spell.get("icon_id", 0)),
                "Name_Lang_deDE": spell_name,
                "Description_Lang_deDE": description,
                "AuraDescription_Lang_deDE": aura_desc_text,
                "AuraDescription_Lang_Mask": aura_desc_mask,
            }
            # 速度百分比覆盖：按光环类型定位效果槽位（如飞行坐骑 310% → 207 光环槽位 309）
            for speed_field, aura_id in SPELL_SPEED_AURA_FIELDS.items():
                speed_value = spell.get(speed_field)
                if not speed_value:
                    continue
                for slot in (1, 2, 3):
                    if spell_template.get(f"EffectAura_{slot}") == aura_id:
                        spell_fields[f"EffectBasePoints_{slot}"] = int(speed_value) - 1
            spell_reason = "新增坐骑召唤法术"
        else:
            # 宠物：官方观赏宠物族模板，无光环叠加；描述沿用官方「右键点击以召唤」句式
            description = str(spell.get("description", "")).strip()
            if not description:
                description = f"右键点击以召唤或解散你的{spell_name}。"
            spell_fields = {
                "ID": int(spell["id"]),
                **PET_SPELL_TEMPLATE,
                "EffectMiscValue_1": int(ct_entry),
                "SpellIconID": int(spell.get("icon_id", 0)),
                "Name_Lang_deDE": spell_name,
                "Description_Lang_deDE": description,
            }
            spell_reason = "新增宠物召唤法术"
        # 真正的 SpellVisualID_1 覆盖（visual_id 字段存的是挂载生物 entry，与此无关）
        if spell.get("spell_visual_id"):
            spell_fields["SpellVisualID_1"] = int(spell["spell_visual_id"])
        plans.append(
            DBCPlanFile(
                dbc_file="Spell.dbc",
                operations=[
                    DBCPlanOperation(
                        action="add",
                        record_id=int(spell["id"]),
                        reason=spell_reason,
                        fields=spell_fields,
                    )
                ],
            )
        )

    # Item.dbc
    item = resource.dbc.item.model_dump(by_alias=True, exclude_none=True)
    if item and item.get("id"):
        plans.append(
            DBCPlanFile(
                dbc_file="Item.dbc",
                operations=[
                    DBCPlanOperation(
                        action="add",
                        record_id=int(item["id"]),
                        reason="新增物品数据",
                        fields={
                            "ID": int(item["id"]),
                            "ClassID": int(item.get("class", 15)),
                            "SubclassID": int(item.get("subclass", 5)),
                            "Material": int(item.get("material", 4)),
                            # 缺 display_id 静默取 0 是客户端除零雷区（见 DBC_ZERO_REF_FIELDS）
                            "DisplayInfoID": int(item.get("display_id", 0)),
                            "InventoryType": int(item.get("inventory_type", 0)),
                            "SheatheType": int(item.get("sheath", 0)),
                            "Sound_override_subclassID": -1,
                        },
                    )
                ],
            )
        )

    # Vehicle.dbc：仅自建载具记录（vehicle_id 非官方 312/315）时生成；
    # 复用官方多座载具时零 DBC 改动。pet 无 vehicle 概念（顶部已按类型守卫）。
    if vehicle and vehicle.vehicle_id not in OFFICIAL_MULTI_SEAT_VEHICLE_IDS:
        vehicle_fields: dict[str, Any] = {
            "ID": int(vehicle.vehicle_id),
            **CUSTOM_VEHICLE_FIELD_DEFAULTS,
        }
        for index, seat_id in enumerate(vehicle.seat_ids):
            vehicle_fields[f"SeatID_{index + 1}"] = int(seat_id)
        plans.append(
            DBCPlanFile(
                dbc_file="Vehicle.dbc",
                operations=[
                    DBCPlanOperation(
                        action="add",
                        record_id=int(vehicle.vehicle_id),
                        reason="新增多人骑乘载具记录",
                        fields=vehicle_fields,
                    )
                ],
            )
        )

    # VehicleSeat.dbc：自建乘客位记录（挂点骨骼 + 偏移）。
    # 官方座位只覆盖到骨骼 21，而载具模型的骨骼可到 50+，想挂在模型后半段必须自建。
    if vehicle and vehicle.seats:
        seat_ops = []
        for spec in vehicle.seats:
            seat_fields: dict[str, Any] = {
                "ID": int(spec.id),
                **CUSTOM_VEHICLE_SEAT_DEFAULTS,
                "AttachmentID": int(spec.attachment_id),
                "AttachmentOffset_1": float(spec.offset_x),
                "AttachmentOffset_2": float(spec.offset_y),
                "AttachmentOffset_3": float(spec.offset_z),
            }
            seat_ops.append(
                DBCPlanOperation(
                    action="add",
                    record_id=int(spec.id),
                    reason="新增多人骑乘座位记录",
                    fields=seat_fields,
                )
            )
        plans.append(DBCPlanFile(dbc_file="VehicleSeat.dbc", operations=seat_ops))

    spell_profile: dict[str, Any] = {"resource_type": resource.resource_type}
    if mount is not None:
        spell_profile["mount_type"] = mount_type
    spell_profile.update(spell_template if mount is not None else PET_SPELL_TEMPLATE)
    return DBCPlan(
        source_dbc_dir=str(settings.wow_dbc_dir),
        output_dbc_dir="output/dbc",
        spell_profile=spell_profile,
        plans=plans,
    )


# 客户端除零雷区字段：写入 0 会让客户端在图标/模型解析路径触发
# #132 INT_DIVIDE_BY_ZERO（2026-11-23 测试服崩溃复盘：YAML 缺 icon_id /
# display_id 时导出静默取 0，SpellIcon.dbc / ItemDisplayInfo.dbc 引用悬空）。
# 两个 scale 字段为防御项（0 缩放必异常）。导出层不拦截（保持数据不全
# 仍可建任务的工作流），由预检 issue 与构建校验统一亮红灯；
# wow-dbc-tool 侧写入时另有 warnings 提示，不设门禁。
DBC_ZERO_REF_FIELDS: dict[str, str] = {
    "SpellIconID": "dbc.spell.icon_id",
    "DisplayInfoID": "dbc.item.display_id",
    "CreatureModelScale": "dbc.creature_display_info.scale",
    "ModelScale": "dbc.creature_model_data.model_scale",
}


@dataclass(frozen=True)
class ZeroRefFinding:
    """DBC 计划中将写入 0 的雷区字段。"""

    dbc_file: str
    record_id: int
    field: str
    message: str


def scan_zero_ref_warnings(dbc_plan: DBCPlan) -> list[ZeroRefFinding]:
    """扫描 DBC 计划中写入 0 的除零雷区字段。

    预检（mount_preview）与构建校验（mount_patch_builder）共用本扫描，
    保证两处判定一致。
    """
    findings: list[ZeroRefFinding] = []
    for plan_file in dbc_plan.plans:
        for op in plan_file.operations:
            for field in DBC_ZERO_REF_FIELDS:
                if op.fields.get(field) == 0:
                    findings.append(
                        ZeroRefFinding(
                            dbc_file=plan_file.dbc_file,
                            record_id=op.record_id,
                            field=field,
                            message=(
                                f"{plan_file.dbc_file} #{op.record_id} 的 {field} 将写入 0"
                                f"（YAML 缺少 {DBC_ZERO_REF_FIELDS[field]}），"
                                "客户端解析时有除零崩溃风险，请补全数据后再构建"
                            ),
                        )
                    )
    return findings


def build_sql_plan(resource: Resource) -> SQLPlan:
    """根据资源生成 SQL 计划。

    mount/pet 共用：creature_model_info / creature_template / item_template /
    creature_template_model / 掉落表按资源现场生成；载具相关两表
    （npc_spellclick_spells / vehicle_template_accessory）仅坐骑配置了
    vehicle 时生成。
    """
    vehicle = resource.vehicle if isinstance(resource, Mount) else None
    tables: list[SQLPlanTable] = []

    # creature_model_info
    cmi = resource.db.creature_model_info.model_dump(exclude_none=True)
    if cmi and cmi.get("display_id"):
        tables.append(
            SQLPlanTable(
                name="creature_model_info",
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
        )

    # creature_template
    ct = resource.db.creature_template.model_dump(exclude_none=True)
    if ct and ct.get("entry"):
        # 保持 entry 在首位，便于阅读；其余字段顺序由 YAML 决定。
        ct_record: dict[str, Any] = {"entry": int(ct["entry"])}
        for key, value in ct.items():
            if key == "entry":
                continue
            ct_record[key] = value
        # 多人骑乘：vehicle 块是载具配置的显式真相源，覆盖 creature_template 的 VehicleId
        if vehicle:
            ct_record["VehicleId"] = int(vehicle.vehicle_id)
        tables.append(
            SQLPlanTable(
                name="creature_template",
                operation="insert",
                records=[ct_record],
            )
        )

    # item_template
    it_full = resource.db.item_template.model_dump(by_alias=True, exclude_none=False)
    spell_id = resource.dbc.spell.id if resource.dbc.spell.id else None
    if it_full and it_full.get("entry"):
        # spellid_2 默认从 dbc.spell.id 推导；若 YAML 已显式填写则保留 YAML 值。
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
        tables.append(
            SQLPlanTable(
                name="item_template",
                operation="insert",
                records=[it_record],
            )
        )

    # creature_template_model：CreatureID 与 creature_template.entry 一一对应，
    # 单显示模型固定 Idx=0；DisplayScale/Probability=1.0，VerifiedBuild=0。
    cdi_id = resource.dbc.creature_display_info.id
    if ct and ct.get("entry") and cdi_id:
        tables.append(
            SQLPlanTable(
                name="creature_template_model",
                operation="insert",
                records=[
                    {
                        "CreatureID": int(ct["entry"]),
                        "Idx": 0,
                        "CreatureDisplayID": int(cdi_id),
                        "DisplayScale": 1.0,
                        "Probability": 1.0,
                        "VerifiedBuild": 0,
                    }
                ],
            )
        )

    # 多人骑乘：npc_spellclick_spells 提供乘客登载入口（aura 236 CONTROL_VEHICLE），
    # vehicle_template_accessory 提供可选挂件。服务端先加载 npc_spellclick_spells
    # 再加载 vehicle_template_accessory 并做挂件校验，故两表须按此顺序输出。
    if vehicle and ct and ct.get("entry"):
        npc_entry = int(ct["entry"])
        tables.append(
            SQLPlanTable(
                name="npc_spellclick_spells",
                operation="insert",
                records=[
                    {
                        "npc_entry": npc_entry,
                        "spell_id": int(vehicle.spellclick_spell_id),
                        "cast_flags": 1,
                        "user_type": 0,
                    }
                ],
            )
        )
        if vehicle.accessories:
            tables.append(
                SQLPlanTable(
                    name="vehicle_template_accessory",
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
            )

    # creature_loot_template / gameobject_loot_template（仅当 DropInfo 提供掉落来源 entry 时生成）
    # DropInfo.rate 为小数表示（0.01 = 1%），而 *_loot_template.Chance
    # 字段是 0-100 的百分比（参考 LootMgr.cpp:318 _chance >= 100.0f 视为必掉），
    # 因此生成 SQL 时需把 rate 乘以 100；round 消除浮点噪声（如 0.035*100）。
    drop = resource.drop
    if drop and drop.entry and it_full and it_full.get("entry"):
        item_entry = int(it_full["entry"])
        chance = round(drop.rate * 100.0, 4) if drop.rate is not None else 100.0
        tables.append(
            SQLPlanTable(
                name=(
                    "creature_loot_template"
                    if drop.source == "creature"
                    else "gameobject_loot_template"
                ),
                operation="insert",
                records=[
                    {
                        "Entry": int(drop.entry),
                        "Item": item_entry,
                        "Reference": 0,
                        "Chance": chance,
                        "QuestRequired": 0,
                        "LootMode": 1,
                        "GroupId": 0,
                        "MinCount": 1,
                        "MaxCount": 1,
                    }
                ],
            )
        )

    return SQLPlan(
        target_database="acore_world",
        output_sql_file="output/db_patch.sql",
        tables=tables,
    )


def _read_existing_manifest(job_dir: Path) -> dict[str, Any] | None:
    """读取已存在的 job.json；缺失或损坏时返回 None。"""
    job_json = job_dir / "job.json"
    if not job_json.exists():
        return None
    try:
        with job_json.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) and data.get("job_id") else None


def create_patch_job(resource_type: str, resource_id: int) -> PatchJobManifest:
    """为单个资源创建补丁任务。

    任务目录仅写入 job.json 元数据；资源定义以 data/resources/ 下的
    YAML 为唯一真相源，构建阶段现场读取。

    Args:
        resource_type: 资源类型，如 mount。
        resource_id: 资源 ID。

    Returns:
        补丁任务 manifest。

    Raises:
        ValueError: 资源不存在或类型不匹配。
    """
    resource = load_resource(resource_type, resource_id)
    if resource is None:
        raise ValueError(f"未找到 {resource_type} ID={resource_id}")
    if resource.resource_type != resource_type:
        raise ValueError(f"资源类型不匹配：期望 {resource_type}，实际 {resource.resource_type}")
    if resource.resource_type not in SUPPORTED_PATCH_RESOURCE_TYPES:
        raise ValueError(
            f"补丁任务仅支持 {'、'.join(SUPPORTED_PATCH_RESOURCE_TYPES)}，"
            f"当前类型 {resource.resource_type}"
        )

    job_id = _build_job_id(resource)
    job_dir = settings.patch_jobs_dir / job_id

    # 已存在的任务：保留构建状态与产物登记，只刷新资源快照字段。
    # 早期实现是无条件 rmtree 重建，导致对一只**已经构建过**的坐骑再次
    # 「创建补丁任务」会把 status 从 generated 退回 requested、清空
    # artifacts 里的产物路径——产物还在磁盘上，但登记丢了，审查步骤
    # 就再也读不到校验报告。
    existing = _read_existing_manifest(job_dir)
    if existing is not None:
        # job.json 可能被 builder/外部脚本裸写成枚举外状态（如剔除时代的
        # cancelled），直传会让 model_validate 抛错、整个 export 500——
        # 与 patch_batches._job_status 同口径归一化为 failed。
        if str(existing.get("status") or "") not in ("requested", "generated", "applied", "failed"):
            existing = {**existing, "status": "failed"}
        manifest = PatchJobManifest.model_validate(existing)
        manifest.resource_name = resource.official_db.name or resource.model_folder
        manifest.resource_model_folder = resource.model_folder
        manifest.updated_at = datetime.now(UTC).isoformat()
        _write_json(job_dir / "job.json", manifest.model_dump(exclude_none=False))
        return manifest

    # 全新任务：目录里可能残留没有 job.json 的旧文件，整体清掉
    if job_dir.exists():
        shutil.rmtree(job_dir)
    _ensure_dir(job_dir)

    manifest = PatchJobManifest(
        job_id=job_id,
        created_at=datetime.now(UTC).isoformat(),
        created_by="system",
        resource_type=resource.resource_type,
        resource_id=resource.id,
        resource_name=resource.official_db.name or resource.model_folder,
        resource_model_folder=resource.model_folder,
        status="requested",
    )
    _write_json(job_dir / "job.json", manifest.model_dump(exclude_none=False))

    return manifest


def _load_manifest_file(job_dir: Path) -> PatchJobManifest | None:
    """从任务目录读取 job.json。"""
    manifest_path = job_dir / "job.json"
    if not manifest_path.exists():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return PatchJobManifest(**data)
    except (json.JSONDecodeError, ValueError):
        return None


def list_patch_jobs(
    resource_type: str | None = None,
    resource_id: int | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """列出补丁任务。

    Args:
        resource_type: 按资源类型过滤。
        resource_id: 按资源 ID 过滤。
        status: 按状态过滤。
        page: 页码。
        page_size: 每页数量。

    Returns:
        分页结果。
    """
    _ensure_dir(settings.patch_jobs_dir)
    jobs: list[PatchJobManifest] = []

    for job_dir in sorted(settings.patch_jobs_dir.iterdir(), reverse=True):
        if not job_dir.is_dir():
            continue
        manifest = _load_manifest_file(job_dir)
        if manifest is None:
            continue
        if resource_type and manifest.resource_type != resource_type:
            continue
        if resource_id is not None and manifest.resource_id != resource_id:
            continue
        if status and manifest.status != status:
            continue
        jobs.append(manifest)

    total = len(jobs)
    start = (page - 1) * page_size
    end = start + page_size

    items = []
    for job in jobs[start:end]:
        dumped = job.model_dump(exclude_none=False)
        dumped["has_validation_report"] = has_validation_report(job)
        items.append(dumped)

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }


def has_validation_report(manifest: PatchJobManifest) -> bool:
    """该任务是否查得到校验报告。

    查找顺序与 ``load_validation_report_by_job`` 一致：先看任务自己登记的
    报告路径，登记丢失（任务被重新创建）时再看批次报告是否仍覆盖它。

    界面据此决定要不要给出「查看校验报告」入口——试运行与从未构建的任务
    没有报告，点进去只会得到 404。
    """
    output = manifest.artifacts.output or {}
    if output.get("validation_report"):
        return True
    return find_batch_for_job(manifest.job_id) is not None


def get_patch_job(job_id: str) -> PatchJobManifest | None:
    """获取单个补丁任务。"""
    job_dir = settings.patch_jobs_dir / job_id
    return _load_manifest_file(job_dir)


def update_patch_job_status(
    job_id: str,
    status: str,
    output_artifacts: dict[str, Any] | None = None,
    summary: str | None = None,
) -> PatchJobManifest | None:
    """更新补丁任务状态。

    Args:
        job_id: 任务 ID。
        status: 新状态。
        output_artifacts: 输出产物清单。值含列表（如 sql_files），故不是 dict[str, str]。
        summary: 摘要。

    Returns:
        更新后的 manifest，若任务不存在则返回 None。
    """
    manifest = get_patch_job(job_id)
    if manifest is None:
        return None

    manifest.status = status  # type: ignore[assignment]
    if output_artifacts:
        manifest.artifacts.output = output_artifacts
    if summary:
        manifest.summary = summary
    manifest.updated_at = datetime.now(UTC).isoformat()
    if status in ("generated", "applied", "failed"):
        manifest.completed_at = datetime.now(UTC).isoformat()

    job_dir = settings.patch_jobs_dir / job_id
    _write_json(job_dir / "job.json", manifest.model_dump(exclude_none=False))
    return manifest


# 与 _build_job_id 的产出一致：{resource_type}_{id:04d}，仅允许小写字母、下划线与四位数字
_JOB_ID_PATTERN = re.compile(r"^[a-z]+_\d{4}$")


def delete_patch_job(job_id: str) -> bool:
    """删除单个补丁任务目录。

    仅移除 `workspace/patch-jobs/{job_id}/`；资源 YAML/DBC 真相源与
    已生成的 SQL/MPQ 产物不在删除范围。

    Args:
        job_id: 任务 ID，必须符合 `{resource_type}_{id:04d}` 命名模式。

    Returns:
        任务存在并删除返回 True，任务不存在返回 False。

    Raises:
        ValueError: job_id 不符合命名模式（防路径穿越）。
        BuildAlreadyRunningError: 构建任务运行中，拒绝删除。
    """
    if not _JOB_ID_PATTERN.match(job_id):
        raise ValueError(f"非法任务 ID: {job_id}")
    if get_build_status()["running"]:
        raise BuildAlreadyRunningError("构建任务运行中，禁止删除任务")

    job_dir = settings.patch_jobs_dir / job_id
    if not job_dir.exists():
        return False

    shutil.rmtree(job_dir)
    return True
