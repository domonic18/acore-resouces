"""补丁任务元数据导出服务门面。

补丁任务目录仅包含轻量的 job.json（任务元数据与状态），
资源定义的唯一真相源始终是 data/resources/ 下的 YAML 文件；
DBC/SQL 计划由补丁构建阶段（app.patches.mount_builder）现场从真相源生成。
内部分为 templates（模板常量）、dbc_plan、sql_plan、assets、jobs 五个模块，
外部一律经本包门面引用公共符号。
"""

from __future__ import annotations

from app.patches.exporter.assets import build_assets_json
from app.patches.exporter.dbc_plan import build_dbc_plan
from app.patches.exporter.jobs import (
    create_patch_job,
    delete_patch_job,
    get_patch_job,
    has_validation_report,
    list_patch_jobs,
    resolve_patch_resource,
    update_patch_job_status,
)
from app.patches.exporter.sql_plan import build_sql_plan
from app.patches.exporter.templates import (
    CUSTOM_VEHICLE_FIELD_DEFAULTS,
    CUSTOM_VEHICLE_SEAT_DEFAULTS,
    LOOT_TABLE_BY_SOURCE,
    PET_SPELL_TEMPLATE,
    PREVIEW_RESOURCE_TYPES,
    SPELL_AURA_DESCRIPTIONS,
    SPELL_COMMON_FIELDS,
    SPELL_DESCRIPTION_FALLBACKS,
    SPELL_SPEED_AURA_FIELDS,
    SPELL_TYPE_TEMPLATES,
    SUPPORTED_PATCH_RESOURCE_TYPES,
    SWIM_SPEED_EFFECT_FIELDS,
    WATER_WALK_EFFECT_FIELDS,
)
from app.patches.exporter.zero_ref import (
    DBC_ZERO_REF_FIELDS,
    ZeroRefFinding,
    scan_zero_ref_warnings,
)

__all__ = [
    "CUSTOM_VEHICLE_FIELD_DEFAULTS",
    "CUSTOM_VEHICLE_SEAT_DEFAULTS",
    "DBC_ZERO_REF_FIELDS",
    "LOOT_TABLE_BY_SOURCE",
    "PET_SPELL_TEMPLATE",
    "PREVIEW_RESOURCE_TYPES",
    "SPELL_AURA_DESCRIPTIONS",
    "SPELL_COMMON_FIELDS",
    "SPELL_DESCRIPTION_FALLBACKS",
    "SPELL_SPEED_AURA_FIELDS",
    "SPELL_TYPE_TEMPLATES",
    "SUPPORTED_PATCH_RESOURCE_TYPES",
    "SWIM_SPEED_EFFECT_FIELDS",
    "WATER_WALK_EFFECT_FIELDS",
    "ZeroRefFinding",
    "build_assets_json",
    "build_dbc_plan",
    "build_sql_plan",
    "create_patch_job",
    "delete_patch_job",
    "get_patch_job",
    "has_validation_report",
    "list_patch_jobs",
    "resolve_patch_resource",
    "scan_zero_ref_warnings",
    "update_patch_job_status",
]
