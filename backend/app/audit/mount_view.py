"""补丁预览服务（所见即所得）。

在创建补丁任务之前，纯读地计算「这次构建会往 DBC / SQL 写入什么」，
并把关联一致性、ID 冲突、资源文件缺失等问题一次列清。

与 dry-run 的区别：
- dry-run（patch build --dry-run）需要先有 job.json，会往
  workspace/patch-jobs/*/plans/ 落盘；
- 本预览不落盘、不建任务，只在内存中计算，因此可以放在流程的第 5 步。
"""

from __future__ import annotations

from typing import Any

from app.patches.exporter import (
    build_assets_json,
    build_dbc_plan,
    build_sql_plan,
    scan_zero_ref_warnings,
)
from app.patches.mount_builder import (
    find_existing_dbc_records,
    sanitize_model_folder,
)
from app.resources.item_validation import check_item_rules
from app.resources.repository import resource_slug
from app.resources.store import list_resources
from app.resources.validation import (
    ID_CHECKED_RESOURCE_TYPES,
    check_duplicate_resource_ids,
    check_resource_relationships,
    compute_required_fields,
    duplicate_issues_to_out,
    relationship_checks_to_out,
)
from app.schemas.flow import DuplicateIssueOut, RelationshipCheckOut, RequiredFieldsReport
from app.schemas.patch import (
    DbcPlan,
    MountPatchPreviewOut,
    PreviewAssets,
    PreviewIssue,
    SqlPlan,
)
from app.schemas.resource import Item, Resource


def _duplicate_scope(resource: Resource) -> list[Resource]:
    """重复检查的资源范围：坐骑 / 变装跨类型，其余只看同类型。"""
    if resource.resource_type in ID_CHECKED_RESOURCE_TYPES:
        return list_resources()
    return list_resources(resource.resource_type)


def build_patch_preview(
    resource: Resource,
    id_cache: dict[str, set[int]] | None = None,
    all_resources: list[Resource] | None = None,
) -> MountPatchPreviewOut:
    """构建补丁预览。

    Args:
        resource: 目标资源。
        id_cache: 跨调用复用的「DBC 文件名 → 已占用 ID 集合」缓存。
            批量预览时传入可避免重复加载 DBC 文件。
        all_resources: 全部同类型资源，用于 ID 查重。
            批量预览时传入可避免重复读取全部 YAML。

    Returns:
        包含 DBC 计划、SQL 计划、资源文件、关联校验与问题列表的预览结果。
    """
    issues: list[PreviewIssue] = []

    relationships = relationship_checks_to_out(check_resource_relationships(resource))

    # 坐骑与变装共享 DBC / 物品 ID 空间，重复检查跨类型
    resources = all_resources if all_resources is not None else _duplicate_scope(resource)
    duplicates: list[DuplicateIssueOut] = duplicate_issues_to_out(
        check_duplicate_resource_ids(resources, focus_resource=resource),
        resources,
    )

    required_fields = compute_required_fields(resource)

    dbc_plan, sql_plan = _build_plans(resource, issues)

    existing_records = find_existing_dbc_records(dbc_plan, id_cache)
    existing_refs = {
        (rec["dbc_file"], rec["record_id"]) for rec in existing_records if rec["exists"]
    }

    issues.extend(
        PreviewIssue(
            severity="warning",
            code="dbc_record_exists",
            message=(
                f"{occupied['dbc_file']} #{occupied['record_id']} 已存在，"
                "构建时会被跳过（不覆盖已有记录）"
            ),
            actual=occupied["record_id"],
        )
        for occupied in existing_records
        if occupied["exists"]
    )

    # 除零雷区：计划中将写入 0 的引用字段。已存在的记录构建时会跳过、
    # 不会真的写入 0，因此不报。
    for finding in scan_zero_ref_warnings(dbc_plan):
        if (finding.dbc_file, finding.record_id) in existing_refs:
            continue
        issues.append(
            PreviewIssue(
                severity="error",
                code="dbc_zero_ref",
                message=finding.message,
            )
        )

    assets = PreviewAssets(**build_assets_json(resource))
    # 变装原生 display 款没有模型目录，不查资产就位（只有图标链）
    if resource.model_folder is not None:
        _check_assets(assets, issues)

    for check in relationships:
        if check.status == "mismatch":
            issues.append(
                PreviewIssue(
                    severity="error",
                    code=f"relationship_{check.rule.key}",
                    message=f"{check.rule.name} 不一致：{check.rule.description}",
                    expected=check.common_value,
                )
            )
        elif check.status == "missing":
            issues.append(
                PreviewIssue(
                    severity="warning",
                    code=f"relationship_{check.rule.key}",
                    message=f"{check.rule.name} 缺少字段：{check.rule.description}",
                )
            )

    for duplicate in duplicates:
        names = ", ".join(
            f"{r.id:04d}-{r.model_folder or r.name or r.resource_type}" for r in duplicate.resources
        )
        issues.append(
            PreviewIssue(
                severity="error",
                code="duplicate_id",
                message=f"{duplicate.field}={duplicate.value} 与其它资源重复：{names}",
                actual=duplicate.value,
            )
        )

    issues.extend(
        PreviewIssue(
            severity=item_issue.severity,
            code=item_issue.code,
            message=item_issue.message,
        )
        for item_issue in check_item_rules(resource, peers=resources, id_cache=id_cache)
    )
    if isinstance(resource, Item) and resource.external_sql_owner:
        owner = resource.external_sql_owner
        issues.append(
            PreviewIssue(
                severity="warning",
                code="external_sql_owner",
                message=f"SQL 由外部模块维护（{owner}），系统不导出该物品 SQL",
            )
        )

    issues.extend(
        PreviewIssue(
            severity="error",
            code="missing_required_field",
            message=f"必填字段未填写：{field.label}（{field.path}）",
        )
        for field in required_fields.missing
    )

    ready = not any(issue.severity == "error" for issue in issues)

    return MountPatchPreviewOut(
        resource_type=resource.resource_type,
        resource_id=resource.id,
        resource_name=resource.official_db.name or resource_slug(resource),
        model_folder=resource.model_folder,
        dbc_plan=dbc_plan,
        sql_plan=sql_plan,
        assets=assets,
        relationships=relationships,
        duplicates=duplicates,
        required_fields=required_fields,
        issues=issues,
        ready=ready,
    )


def _build_plans(
    resource: Resource,
    issues: list[PreviewIssue],
) -> tuple[DbcPlan, SqlPlan]:
    """生成 DBC/SQL 计划；生成失败时降级为空计划并记录问题。

    计划生成可能因特性冲突抛 ValueError（例如同时标注「水面行走」与
    「水下骑乘」，两者争用法术第三效果槽位）。这属于预检不通过而非
    请求错误，因此降级处理而不是向上抛。
    """
    try:
        return build_dbc_plan(resource), build_sql_plan(resource)
    except ValueError as exc:
        issues.append(
            PreviewIssue(
                severity="error",
                code="plan_generation_failed",
                message=f"DBC/SQL 计划生成失败：{exc}",
            )
        )
        return (
            DbcPlan(source_dbc_dir="", output_dbc_dir="", plans=[]),
            SqlPlan(target_database="", output_sql_file="", tables=[]),
        )


def _check_assets(assets: PreviewAssets, issues: list[PreviewIssue]) -> None:
    """检查资源文件是否就位。"""
    if not assets.exists:
        issues.append(
            PreviewIssue(
                severity="error",
                code="assets_missing",
                message=f"资源目录不存在：{assets.source_dir or assets.model_folder}",
            )
        )
        return

    if not assets.m2_files:
        issues.append(
            PreviewIssue(
                severity="error",
                code="m2_missing",
                message=f"资源目录内未找到 .m2 模型文件：{assets.source_dir}",
            )
        )

    if not assets.matched_textures:
        issues.append(
            PreviewIssue(
                severity="warning",
                code="textures_unmatched",
                message="未找到与贴图变体匹配的 .blp 文件，资源将使用默认贴图",
            )
        )

    if assets.model_folder is None:
        return
    sanitized = sanitize_model_folder(assets.model_folder)
    if sanitized != assets.model_folder:
        issues.append(
            PreviewIssue(
                severity="warning",
                code="model_folder_not_sanitized",
                message=(f"model_folder 含中文或空格，构建时会自动清理为 {sanitized}"),
                expected=sanitized,
                actual=assets.model_folder,
            )
        )


def preview_relationship_report(resource: Resource) -> dict[str, Any]:
    """返回资源的关联校验摘要（不含 DBC/SQL 计划）。

    Args:
        resource: 目标资源。

    Returns:
        关联校验结果与重复 ID 列表。
    """
    relationships: list[RelationshipCheckOut] = relationship_checks_to_out(
        check_resource_relationships(resource)
    )
    # 坐骑与变装共享 DBC / 物品 ID 空间，重复检查跨类型
    scope = _duplicate_scope(resource)
    duplicates = duplicate_issues_to_out(
        check_duplicate_resource_ids(scope, focus_resource=resource),
        scope,
    )
    required_fields: RequiredFieldsReport = compute_required_fields(resource)
    return {
        "relationships": relationships,
        "duplicates": duplicates,
        "required_fields": required_fields,
    }
