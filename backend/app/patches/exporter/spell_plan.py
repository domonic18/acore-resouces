"""Spell.dbc 计划生成：坐骑 / 宠物召唤法术字段与新增记录。"""

from __future__ import annotations

from typing import Any

from app.dbc.registry import SPELL
from app.patches.exporter.templates import (
    PET_SPELL_TEMPLATE,
    SPELL_AURA_DESCRIPTIONS,
    SPELL_COMMON_FIELDS,
    SPELL_DESCRIPTION_FALLBACKS,
    SPELL_SPEED_AURA_FIELDS,
)
from app.schemas.patch import DbcPlanFile, DbcPlanOperation
from app.schemas.resource import Resource


def build_mount_spell_plan(
    resource: Resource,
    spell_template: dict[str, Any],
    mount_type: str,
) -> DbcPlanFile | None:
    """Spell.dbc 计划（坐骑召唤法术）。"""
    spell, ct_entry = _spell_target(resource)
    if spell is None:
        return None
    spell_fields = _mount_spell_fields(
        spell, _spell_name(resource, spell), ct_entry, spell_template, mount_type
    )
    return _spell_plan_file(spell, spell_fields, "新增坐骑召唤法术")


def build_pet_spell_plan(resource: Resource) -> DbcPlanFile | None:
    """Spell.dbc 计划（宠物召唤法术）。"""
    spell, ct_entry = _spell_target(resource)
    if spell is None:
        return None
    spell_fields = _pet_spell_fields(spell, _spell_name(resource, spell), ct_entry)
    return _spell_plan_file(spell, spell_fields, "新增宠物召唤法术")


def _spell_target(resource: Resource) -> tuple[dict[str, Any] | None, int]:
    """取 (Spell.dbc 字段, 挂载生物 entry)；缺任一即不生成法术计划。"""
    spell = resource.dbc.spell.model_dump(exclude_none=True)
    ct_entry = resource.db.creature_template.entry
    if not (spell and spell.get("id") and ct_entry):
        return None, 0
    return spell, int(ct_entry)


def _spell_name(resource: Resource, spell: dict[str, Any]) -> str:
    """法术名称：YAML 显式名 → 官方名 → 模型目录。"""
    return str(spell.get("name") or resource.official_db.name or resource.model_folder)


def _spell_plan_file(
    spell: dict[str, Any], spell_fields: dict[str, Any], reason: str
) -> DbcPlanFile:
    """Spell.dbc 新增记录计划（含 SpellVisualID_1 覆盖）。"""
    # 真正的 SpellVisualID_1 覆盖（visual_id 字段存的是挂载生物 entry，与此无关）
    if spell.get("spell_visual_id"):
        spell_fields["SpellVisualID_1"] = int(spell["spell_visual_id"])
    return DbcPlanFile(
        dbc_file=SPELL.name,
        operations=[
            DbcPlanOperation(
                action="add",
                record_id=int(spell["id"]),
                reason=reason,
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
