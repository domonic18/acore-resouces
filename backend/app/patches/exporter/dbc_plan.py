"""DBC 修改计划生成：CreatureModelData / CreatureDisplayInfo / Spell / Item。"""

from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.dbc.registry import (
    CREATURE_DISPLAY_INFO,
    CREATURE_MODEL_DATA,
    ITEM,
    SPELL,
)
from app.patches.exporter.templates import (
    PET_SPELL_TEMPLATE,
    SPELL_AURA_DESCRIPTIONS,
    SPELL_COMMON_FIELDS,
    SPELL_DESCRIPTION_FALLBACKS,
    SPELL_SPEED_AURA_FIELDS,
    SPELL_TYPE_TEMPLATES,
    SWIM_SPEED_EFFECT_FIELDS,
    WATER_WALK_EFFECT_FIELDS,
)
from app.patches.exporter.vehicle_plan import build_vehicle_plan, build_vehicle_seat_plan
from app.preview.texture_variations import TEXTURE_VARIATION_DBC_FIELDS, TEXTURE_VARIATION_FIELDS
from app.schemas.patch import DbcPlan, DbcPlanFile, DbcPlanOperation
from app.schemas.resource import Costume, Mount, Resource


def build_dbc_plan(resource: Resource) -> DbcPlan:
    """根据资源生成 DBC 修改计划。

    mount/pet 共用：CreatureModelData / CreatureDisplayInfo / Spell / Item
    四块按资源现场生成；Spell 字段模板按资源类型选择（坐骑按 mount_type
    分模板并注入特性效果，宠物用官方观赏宠物族模板）；载具相关两块
    （Vehicle / VehicleSeat）仅坐骑配置了 vehicle 时生成。

    costume：只有 Item 一块是必有的；自定义模型（model_folder 非空）才带
    CreatureModelData / CreatureDisplayInfo，没有 Spell 行（变身走模块法术 18282）。
    """
    if isinstance(resource, Costume):
        return _build_costume_plan(resource)

    mount = resource if isinstance(resource, Mount) else None
    # pet 无 mount_type；取「陆地坐骑」仅作 dict.get 的占位键，pet 分支不使用
    mount_type = (mount.mount_type or "陆地坐骑") if mount else "陆地坐骑"
    spell_template: dict[str, Any] = (
        _prepare_mount_spell_template(mount, mount_type) if mount is not None else {}
    )
    vehicle = mount.vehicle if mount else None

    plan_files = (
        _build_cmd_plan(resource),
        _build_cdi_plan(resource),
        _build_spell_plan(resource, mount, mount_type, spell_template),
        _build_item_plan(resource),
        build_vehicle_plan(vehicle),
        build_vehicle_seat_plan(vehicle),
    )

    spell_profile: dict[str, Any] = {"resource_type": resource.resource_type}
    if mount is not None:
        spell_profile["mount_type"] = mount_type
    spell_profile.update(spell_template if mount is not None else PET_SPELL_TEMPLATE)
    return DbcPlan(
        source_dbc_dir=str(settings.wow_dbc_dir),
        output_dbc_dir="output/dbc",
        spell_profile=spell_profile,
        plans=[plan for plan in plan_files if plan is not None],
    )


def _build_costume_plan(resource: Costume) -> DbcPlan:
    """变装 DBC 计划：Item 必有；CMD / CDI 仅自定义模型款（YAML 显式声明 id 才生成）。"""
    plan_files = (
        _build_cmd_plan(resource),
        _build_cdi_plan(resource),
        _build_item_plan(resource),
    )
    return DbcPlan(
        source_dbc_dir=str(settings.wow_dbc_dir),
        output_dbc_dir="output/dbc",
        spell_profile={"resource_type": "costume"},
        plans=[plan for plan in plan_files if plan is not None],
    )


def _prepare_mount_spell_template(mount: Mount, mount_type: str) -> dict[str, Any]:
    """按坐骑类型取法术模板副本并注入特性第三效果组（水面行走/水下骑乘）。"""
    spell_template = SPELL_TYPE_TEMPLATES.get(mount_type, SPELL_TYPE_TEMPLATES["陆地坐骑"]).copy()
    # 水上模板槽 2 已带游泳光环时无需追加（swim_speed 覆盖写槽 2）；
    # 地面双标签会争抢槽 3，显式报错。
    features = mount.special_features
    has_swim_aura = SWIM_SPEED_EFFECT_FIELDS["EffectAura_3"] in (
        spell_template.get("EffectAura_2"),
        spell_template.get("EffectAura_3"),
    )
    if "水面行走" in features and "水下骑乘" in features and not has_swim_aura:
        raise ValueError(f"坐骑 {mount.id} 同时标注水面行走与水下骑乘，第三效果槽位冲突")
    if "水面行走" in features:
        spell_template.update(WATER_WALK_EFFECT_FIELDS)
    if "水下骑乘" in features and not has_swim_aura:
        spell_template.update(SWIM_SPEED_EFFECT_FIELDS)
    return spell_template


def _build_cmd_plan(resource: Resource) -> DbcPlanFile | None:
    """CreatureModelData.dbc 计划。"""
    cmd = resource.dbc.creature_model_data.model_dump(exclude_none=True)
    if not (cmd and cmd.get("id")):
        return None
    return DbcPlanFile(
        dbc_file=CREATURE_MODEL_DATA.name,
        operations=[
            DbcPlanOperation(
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


def _build_cdi_plan(resource: Resource) -> DbcPlanFile | None:
    """CreatureDisplayInfo.dbc 计划。"""
    cdi = resource.dbc.creature_display_info.model_dump(exclude_none=True)
    if not (cdi and cdi.get("id")):
        return None
    # 字段顺序与类型参考 CreatureDisplayInfo.schema.json
    cdi_fields: list[tuple[str, str, Any, Any]] = [
        ("ID", "id", int, 0),
        ("ModelID", "model_id", int, 0),
        ("SoundID", "sound_id", int, 0),
        ("ExtendedDisplayInfoID", "extra_display_information_id", int, 0),
        ("CreatureModelScale", "scale", float, 1.0),
        ("CreatureModelAlpha", "opacity", int, 255),
        *(
            (dbc_field, yaml_field, str, "")
            for dbc_field, yaml_field in zip(
                TEXTURE_VARIATION_DBC_FIELDS, TEXTURE_VARIATION_FIELDS, strict=True
            )
        ),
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

    return DbcPlanFile(
        dbc_file=CREATURE_DISPLAY_INFO.name,
        operations=[
            DbcPlanOperation(
                action="add",
                record_id=int(cdi["id"]),
                reason="新增显示信息",
                fields=fields,
            )
        ],
    )


def _build_spell_plan(
    resource: Resource,
    mount: Mount | None,
    mount_type: str,
    spell_template: dict[str, Any],
) -> DbcPlanFile | None:
    """Spell.dbc 计划。

    召唤法术挂载的生物来自 creature_template.entry（EffectMiscValue_1），
    因此缺少生物 entry 时不生成法术计划（校验层会另行提示不一致）。
    """
    spell = resource.dbc.spell.model_dump(exclude_none=True)
    ct_entry = resource.db.creature_template.entry
    if not (spell and spell.get("id") and ct_entry):
        return None
    spell_name = str(spell.get("name") or resource.official_db.name or resource.model_folder)
    if mount is not None:
        spell_fields = _mount_spell_fields(
            spell, spell_name, int(ct_entry), spell_template, mount_type
        )
        spell_reason = "新增坐骑召唤法术"
    else:
        spell_fields = _pet_spell_fields(spell, spell_name, int(ct_entry))
        spell_reason = "新增宠物召唤法术"
    # 真正的 SpellVisualID_1 覆盖（visual_id 字段存的是挂载生物 entry，与此无关）
    if spell.get("spell_visual_id"):
        spell_fields["SpellVisualID_1"] = int(spell["spell_visual_id"])
    return DbcPlanFile(
        dbc_file=SPELL.name,
        operations=[
            DbcPlanOperation(
                action="add",
                record_id=int(spell["id"]),
                reason=spell_reason,
                fields=spell_fields,
            )
        ],
    )


def _mount_spell_fields(
    spell: dict[str, Any],
    spell_name: str,
    ct_entry: int,
    spell_template: dict[str, Any],
    mount_type: str,
) -> dict[str, Any]:
    """坐骑召唤法术字段：公共字段 + 类型模板 + 光环描述与速度覆盖。"""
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
        "EffectMiscValue_1": ct_entry,
        # 缺 icon_id 静默取 0 是客户端除零雷区（见 DBC_ZERO_REF_FIELDS）
        "SpellIconID": int(spell.get("icon_id", 0)),
        "Name_Lang_deDE": spell_name,
        "Description_Lang_deDE": description,
        "AuraDescription_Lang_deDE": aura_desc_text,
        "AuraDescription_Lang_Mask": aura_desc_mask,
    }
    _apply_speed_overrides(spell_fields, spell, spell_template)
    return spell_fields


def _apply_speed_overrides(
    spell_fields: dict[str, Any],
    spell: dict[str, Any],
    spell_template: dict[str, Any],
) -> None:
    """速度百分比覆盖：按光环类型定位效果槽位（如飞行坐骑 310% → 207 光环槽位 309）。"""
    for speed_field, aura_id in SPELL_SPEED_AURA_FIELDS.items():
        speed_value = spell.get(speed_field)
        if not speed_value:
            continue
        for slot in (1, 2, 3):
            if spell_template.get(f"EffectAura_{slot}") == aura_id:
                spell_fields[f"EffectBasePoints_{slot}"] = int(speed_value) - 1


def _pet_spell_fields(spell: dict[str, Any], spell_name: str, ct_entry: int) -> dict[str, Any]:
    """宠物召唤法术字段：官方观赏宠物族模板，无光环叠加；描述沿用「右键点击以召唤」句式。"""
    description = str(spell.get("description", "")).strip()
    if not description:
        description = f"右键点击以召唤或解散你的{spell_name}。"
    return {
        "ID": int(spell["id"]),
        **PET_SPELL_TEMPLATE,
        "EffectMiscValue_1": ct_entry,
        "SpellIconID": int(spell.get("icon_id", 0)),
        "Name_Lang_deDE": spell_name,
        "Description_Lang_deDE": description,
    }


def _build_item_plan(resource: Resource) -> DbcPlanFile | None:
    """Item.dbc 计划。"""
    item = resource.dbc.item.model_dump(by_alias=True, exclude_none=True)
    if not (item and item.get("id")):
        return None
    return DbcPlanFile(
        dbc_file=ITEM.name,
        operations=[
            DbcPlanOperation(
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
