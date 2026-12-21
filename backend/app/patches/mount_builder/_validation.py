"""单任务一致性校验。

validate_job 对现场构建的资源 + SQL 计划 + 源 DBC 做跨层一致性检查；
载具/挂件/特性标签相关的主题校验拆至 `_feature_checks`，变装（无四件套 /
载具）的物品链 / 渠道 / 形态 Display 校验拆至 `_costume_checks`。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.paths import wow_dbc_dir
from app.patches.constants import SqlTable
from app.patches.context import JobContext, sanitize_model_folder
from app.patches.exporter import scan_zero_ref_warnings
from app.schemas.resource import Costume, Mount, Resource

from ._checks import (
    JobValidation,
    ValidationResult,
    find_sql_record,
    is_ascii_path,
    normalize_path,
)
from ._costume_checks import check_costume_job
from ._dbc import record_by_id
from ._feature_checks import (
    check_accessory_tag_consistency,
    check_spell_feature_effects,
    check_vehicle_consistency,
)


def validate_job(ctx: JobContext, mpq_assets: list[Path]) -> JobValidation:
    """对单个任务执行一致性校验，返回校验结果。"""
    resource = ctx.resource
    sql_plan = ctx.sql_plan.model_dump()
    assets = ctx.assets

    checks: list[ValidationResult] = []
    if isinstance(resource, Costume):
        # 变装没有四件套 / 载具 / 特性，走物品链 + 渠道 + 形态 Display 校验；
        # 自带模型的款再复用坐骑的模型路径 / 资产闭包检查（docs/arch/08 §三校验 6）
        checks.extend(check_costume_job(ctx, sql_plan))
        if resource.has_model:
            cmd_record = record_by_id(
                wow_dbc_dir() / "CreatureModelData.dbc", resource.dbc.creature_model_data.id
            )
            checks.extend(_model_path_checks(cmd_record, mpq_assets))
            checks.extend(_asset_closure_checks(assets))
    else:
        cmd_record = record_by_id(
            wow_dbc_dir() / "CreatureModelData.dbc", resource.dbc.creature_model_data.id
        )
        cdi_record = record_by_id(
            wow_dbc_dir() / "CreatureDisplayInfo.dbc", resource.dbc.creature_display_info.id
        )
        checks.extend(_id_relationship_checks(resource, sql_plan, cdi_record))
        checks.extend(_model_path_checks(cmd_record, mpq_assets))
        checks.extend(_asset_closure_checks(assets))

        # 载具/挂件/特性校验依赖 Mount 专属字段（vehicle / special_features），
        # pet 任务没有这些概念，跳过该组。
        mount = resource if isinstance(resource, Mount) else None
        if mount is not None:
            check_vehicle_consistency(mount, sql_plan, checks)
            check_accessory_tag_consistency(mount, mount.vehicle, checks)
            check_spell_feature_effects(mount, checks)
    checks.extend(_zero_ref_checks(ctx))

    passed = all(c.passed or c.severity == "warning" for c in checks)
    return JobValidation(
        job_id=ctx.job_id,
        mount_name=resource.official_db.name or ctx.job_id,
        passed=passed,
        checks=checks,
    )


def _id_relationship_checks(
    resource: Resource,
    sql_plan: dict[str, Any],
    cdi_record: dict[str, Any] | None,
) -> list[ValidationResult]:
    """DBC 与 SQL 计划之间的 ID 关联（spell/item/creature 四件套）。

    Args:
        resource: 任务资源。
        sql_plan: 现场 SQL 计划（已 model_dump）。
        cdi_record: 源 CreatureDisplayInfo.dbc 中该资源 ID 的记录（无则 None）。
    """
    spell_id = resource.dbc.spell.id
    cmd_id = resource.dbc.creature_model_data.id
    cdi_id = resource.dbc.creature_display_info.id
    visual_id = resource.dbc.spell.visual_id
    ct_entry = resource.db.creature_template.entry

    it_record = find_sql_record(sql_plan, SqlTable.ITEM_TEMPLATE) or {}
    it_spellid_2 = it_record.get("spellid_2")
    # AzerothCore 的 creature_template 已无 modelid1 列，显示模型关联由
    # creature_template_model 表（CreatureID ↔ CreatureDisplayID）承担。
    ctm_record = find_sql_record(sql_plan, SqlTable.CREATURE_TEMPLATE_MODEL) or {}
    ctm_creature_id = ctm_record.get("CreatureID")
    ctm_display_id = ctm_record.get("CreatureDisplayID")
    cmi_record = find_sql_record(sql_plan, SqlTable.CREATURE_MODEL_INFO) or {}
    cmi_display_id_sql = cmi_record.get("DisplayID") or cmi_record.get("display_id")

    cdi_model_id = cdi_record.get("ModelID") if cdi_record else None

    return [
        ValidationResult(
            name="spell_id_matches_item_template_spellid_2",
            passed=spell_id == it_spellid_2,
            expected=spell_id,
            actual=it_spellid_2,
            message="法术 ID 必须与 item_template.spellid_2 一致",
        ),
        ValidationResult(
            name="creature_model_data_id_matches_display_info_model_id",
            passed=cmd_id is not None and cmd_id == cdi_model_id,
            expected=cmd_id,
            actual=cdi_model_id,
            message="CreatureModelData.ID 必须与 CreatureDisplayInfo.ModelID 一致",
        ),
        ValidationResult(
            name="creature_display_info_id_matches_creature_template_model",
            passed=(
                cdi_id is not None
                and ctm_display_id == cdi_id
                and (ct_entry is None or ctm_creature_id == ct_entry)
            ),
            expected={"CreatureID": ct_entry, "CreatureDisplayID": cdi_id},
            actual={"CreatureID": ctm_creature_id, "CreatureDisplayID": ctm_display_id},
            message=(
                "creature_template_model.CreatureDisplayID 必须与 CreatureDisplayInfo.ID 一致，"
                "CreatureID 必须与 creature_template.entry 一致"
            ),
        ),
        ValidationResult(
            name="creature_display_info_id_matches_creature_model_info_display_id",
            passed=cdi_id is not None and cdi_id == cmi_display_id_sql,
            expected=cdi_id,
            actual=cmi_display_id_sql,
            message="CreatureDisplayInfo.ID 必须与 creature_model_info.display_id 一致",
        ),
        ValidationResult(
            name="creature_template_entry_matches_spell_visual_id",
            passed=ct_entry is not None and ct_entry == visual_id,
            expected=visual_id,
            actual=ct_entry,
            message="creature_template.entry 必须与 spell.visual_id 一致",
        ),
    ]


def _model_path_checks(
    cmd_record: dict[str, Any] | None,
    mpq_assets: list[Path],
) -> list[ValidationResult]:
    """CreatureModelData.ModelName 与 MPQ 内实际模型路径的对应及 ASCII 约束。"""
    model_name_in_dbc = cmd_record.get("ModelName") if cmd_record else None
    mpq_asset_strs = [str(p) for p in mpq_assets]
    normalized_dbc_path = normalize_path(model_name_in_dbc or "")
    path_matches = bool(normalized_dbc_path) and any(
        normalize_path(p) == normalized_dbc_path for p in mpq_asset_strs
    )
    non_ascii = [str(p) for p in mpq_assets if not is_ascii_path(str(p))]

    return [
        ValidationResult(
            name="creature_model_data_path_matches_mpq",
            passed=path_matches,
            expected=mpq_asset_strs,
            actual=model_name_in_dbc,
            message="CreatureModelData.dbc 中的模型路径必须与 MPQ 中的实际文件路径一致",
        ),
        ValidationResult(
            name="creature_model_data_path_ascii_only",
            passed=is_ascii_path(model_name_in_dbc or ""),
            expected="ASCII 且无空格",
            actual=model_name_in_dbc,
            message="CreatureModelData.dbc 中的模型路径必须全英文、无空格、无中文",
        ),
        ValidationResult(
            name="mpq_model_paths_ascii_only",
            passed=not non_ascii,
            expected="所有路径均为 ASCII 且无空格",
            actual=non_ascii,
            message="MPQ 中的模型文件路径包含非 ASCII 或空格；历史补丁中可能存在此类文件",
            severity="warning",
        ),
    ]


def _asset_closure_checks(assets: dict[str, Any]) -> list[ValidationResult]:
    """客户端文件闭包解析结果与 model_folder 清理状态。"""
    closure_resolved = bool(assets.get("closure_resolved"))
    excluded = assets.get("closure_excluded") or []
    raw_folder = assets.get("model_folder") or ""
    sanitized = sanitize_model_folder(raw_folder)

    return [
        ValidationResult(
            name="asset_closure_resolved",
            passed=closure_resolved,
            expected="客户端文件闭包可解析（模型 → 皮肤 → 贴图 → 外部动画）",
            actual="已解析" if closure_resolved else "模型文件缺失或无法解析",
            message="闭包解析不出来时补丁会退回整目录复制；模型路径对不上的问题由 "
            "creature_model_data_path_matches_mpq 报错",
            severity="warning",
        ),
        ValidationResult(
            name="asset_closure_no_excluded_files",
            passed=not excluded,
            expected="没有需要排除的文件",
            actual=excluded,
            message="越界的外部动画已排除出补丁（发进去会让客户端崩溃）",
            severity="warning",
        ),
        ValidationResult(
            name="model_folder_sanitized_no_chinese_or_spaces",
            passed=raw_folder == sanitized,
            expected=sanitized,
            actual=raw_folder,
            message="model_folder 清理后不应改变，说明原始值包含中文或空格；脚本已自动清理输出路径",
            severity="warning",
        ),
    ]


def _zero_ref_checks(ctx: JobContext) -> list[ValidationResult]:
    """除零雷区（2026-11-23 客户端崩溃复盘）：计划将写入 0 的引用字段。

    已存在的记录构建时会被跳过、不会真的写入 0，因此不报。
    """
    return [
        ValidationResult(
            name="dbc_zero_ref_field",
            passed=False,
            expected=f"{finding.dbc_file} #{finding.record_id} {finding.field} 非 0",
            actual=0,
            message=finding.message,
        )
        for finding in scan_zero_ref_warnings(ctx.dbc_plan)
        if record_by_id(wow_dbc_dir() / finding.dbc_file, finding.record_id) is None
    ]
