"""DBC 修改计划生成：CreatureModelData / CreatureDisplayInfo / Spell / Item。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

from app.core.config import settings
from app.dbc.registry import (
    CREATURE_DISPLAY_INFO,
    CREATURE_MODEL_DATA,
    ITEM,
)
from app.patches.exporter.spell_plan import build_mount_spell_plan, build_pet_spell_plan
from app.patches.exporter.templates import (
    PET_SPELL_TEMPLATE,
    SPELL_TYPE_TEMPLATES,
    SWIM_SPEED_EFFECT_FIELDS,
    WATER_WALK_EFFECT_FIELDS,
)
from app.patches.exporter.vehicle_plan import build_vehicle_plan, build_vehicle_seat_plan
from app.preview.texture_variations import TEXTURE_VARIATION_DBC_FIELDS, TEXTURE_VARIATION_FIELDS
from app.schemas.patch import DbcPlan, DbcPlanFile, DbcPlanOperation
from app.schemas.resource import Mount, Resource


def build_dbc_plan(resource: Resource) -> DbcPlan:
    """按资源类型分派 DBC 修改计划。

    Raises:
        ValueError: 资源类型没有 DBC 计划生成器（如 npc）。
    """
    builder = _PLAN_BUILDERS.get(resource.resource_type)
    if builder is None:
        raise ValueError(f"DBC 计划不支持资源类型：{resource.resource_type}")
    return builder(resource)


def _make_plan(
    spell_profile: dict[str, Any], plan_files: tuple[DbcPlanFile | None, ...]
) -> DbcPlan:
    """组装 DbcPlan（过滤未生成的计划块）。"""
    return DbcPlan(
        source_dbc_dir=str(settings.wow_dbc_dir),
        output_dbc_dir="output/dbc",
        spell_profile=spell_profile,
        plans=[plan for plan in plan_files if plan is not None],
    )


def _build_mount_plan(resource: Resource) -> DbcPlan:
    """坐骑 DBC 计划：CMD / CDI / Spell / Item 四块 + 自定义载具两块。

    Spell 字段模板按 mount_type 分模板并注入特性第三效果组；载具相关两块
    仅配置了 vehicle 时生成。
    """
    mount = cast(Mount, resource)
    mount_type = mount.mount_type or "陆地坐骑"
    spell_template = _prepare_mount_spell_template(mount, mount_type)
    plan_files = (
        _build_cmd_plan(resource),
        _build_cdi_plan(resource),
        build_mount_spell_plan(resource, spell_template, mount_type),
        _build_item_plan(resource),
        build_vehicle_plan(mount.vehicle),
        build_vehicle_seat_plan(mount.vehicle),
    )
    spell_profile: dict[str, Any] = {
        "resource_type": resource.resource_type,
        "mount_type": mount_type,
        **spell_template,
    }
    return _make_plan(spell_profile, plan_files)


def _build_pet_plan(resource: Resource) -> DbcPlan:
    """宠物 DBC 计划：CMD / CDI / Spell（观赏宠物族模板）/ Item，无载具块。"""
    plan_files = (
        _build_cmd_plan(resource),
        _build_cdi_plan(resource),
        build_pet_spell_plan(resource),
        _build_item_plan(resource),
    )
    spell_profile: dict[str, Any] = {
        "resource_type": resource.resource_type,
        **PET_SPELL_TEMPLATE,
    }
    return _make_plan(spell_profile, plan_files)


def _build_costume_plan(resource: Resource) -> DbcPlan:
    """变装 DBC 计划：Item 必有；CMD / CDI 仅自定义模型款（YAML 显式声明 id 才生成）。"""
    plan_files = (
        _build_cmd_plan(resource),
        _build_cdi_plan(resource),
        _build_item_plan(resource),
    )
    return _make_plan({"resource_type": "costume"}, plan_files)


def _build_item_dbc_plan(resource: Resource) -> DbcPlan:
    """物品 DBC 计划：仅写 Item.dbc 一行（无模型、无法术）。"""
    return _make_plan({"resource_type": "item"}, (_build_item_plan(resource),))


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


# 资源类型 → DBC 计划生成器（npc 无 DBC 计划，故意不登记）
_PLAN_BUILDERS: dict[str, Callable[[Resource], DbcPlan]] = {
    "mount": _build_mount_plan,
    "pet": _build_pet_plan,
    "costume": _build_costume_plan,
    "item": _build_item_dbc_plan,
}
