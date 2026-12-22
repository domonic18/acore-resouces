"""资源校验：关联检查分发、全局唯一 ID 重复检查与必填字段统计。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.resources.costume_validation import (
    COSTUME_REQUIRED_FIELD_DEFS,
    check_costume_relationships,
)
from app.resources.item_validation import (
    ITEM_REQUIRED_FIELD_DEFS,
    check_item_relationships,
)
from app.resources.relationships import (
    RelationshipCheck,
    check_mount_relationships,
    check_pet_relationships,
    get_field_value,
    normalize_int,
)
from app.resources.repository import resource_slug
from app.schemas.flow import (
    REQUIRED_FIELD_DEFS,
    DuplicateIssueOut,
    DuplicateResourceOut,
    MissingRequiredField,
    RelationshipCheckOut,
    RelationshipFieldOut,
    RelationshipRuleOut,
    RequiredFieldsReport,
)
from app.schemas.resource import Resource

# 在 YAML 里声明全局唯一 ID（CMD / CDI / 物品）的类型：重复检查跨类型进行
ID_CHECKED_RESOURCE_TYPES: frozenset[str] = frozenset({"mount", "costume", "item"})


def check_resource_relationships(resource: Resource) -> list[RelationshipCheck]:
    """根据资源类型执行关联校验。"""
    if resource.resource_type == "mount":
        return check_mount_relationships(resource)
    if resource.resource_type == "pet":
        return check_pet_relationships(resource)
    if resource.resource_type == "costume":
        return check_costume_relationships(resource)
    if resource.resource_type == "item":
        return check_item_relationships(resource)
    return []


@dataclass
class UniqueIdField:
    """需要全局唯一的资源字段定义。"""

    source: str
    table: str
    field: str

    @property
    def path(self) -> str:
        """`source.table.field` 形式的展示路径。"""
        return f"{self.source}.{self.table}.{self.field}"


@dataclass
class DuplicateIdIssue:
    """跨资源重复 ID 问题。"""

    field: UniqueIdField
    value: int
    resources: list[tuple[int, str]]


# 坐骑资源中需要全局唯一的 ID 字段。
MOUNT_UNIQUE_ID_FIELDS: list[UniqueIdField] = [
    UniqueIdField("dbc", "creature_model_data", "id"),
    UniqueIdField("dbc", "creature_display_info", "id"),
    UniqueIdField("dbc", "spell", "id"),
    UniqueIdField("dbc", "spell", "visual_id"),
    UniqueIdField("dbc", "item", "id"),
    UniqueIdField("db", "creature_template", "entry"),
    UniqueIdField("db", "creature_model_info", "display_id"),
    UniqueIdField("db", "item_template", "entry"),
]


def check_duplicate_resource_ids(
    resources: Sequence[Resource],
    *,
    focus_resource: Resource | None = None,
    id_fields: list[UniqueIdField] | None = None,
) -> list[DuplicateIdIssue]:
    """检查资源列表中是否存在重复的全局唯一 ID。

    Args:
        resources: 待检查的资源列表。
        focus_resource: 若指定，只返回涉及该资源的重复项。
        id_fields: 需要检查的字段列表，默认使用 MOUNT_UNIQUE_ID_FIELDS。

    Returns:
        发现的重复问题列表。
    """
    fields = id_fields or MOUNT_UNIQUE_ID_FIELDS
    groups: dict[tuple[str, int], list[tuple[int, str]]] = {}

    for resource in resources:
        res_key = resource_key(resource)
        for field in fields:
            value = get_field_value(resource, field.source, field.table, field.field)
            normalized = normalize_int(value)
            if normalized is None or normalized <= 0:
                continue
            groups.setdefault((field.path, normalized), []).append(res_key)

    issues: list[DuplicateIdIssue] = []
    for (field_path, value), resource_keys in groups.items():
        # 同一资源在 existing + imported 场景中可能出现两次，需要去重。
        unique_keys = list(dict.fromkeys(resource_keys))
        if len(unique_keys) == 1:
            continue
        if focus_resource is not None:
            focus_key = resource_key(focus_resource)
            if focus_key not in unique_keys:
                continue
        field = next(f for f in fields if f.path == field_path)
        issues.append(DuplicateIdIssue(field=field, value=value, resources=unique_keys))

    return issues


def compute_required_fields(resource: Resource) -> RequiredFieldsReport:
    """统计资源未填写的必填字段。

    坐骑字段定义与前端 apps/web/src/features/resources/requiredFields.ts 的
    REQUIRED_FIELD_DEFS 对齐；变装用后端独立的 COSTUME_REQUIRED_FIELD_DEFS，
    并要求掉落 / 商人至少一个获取渠道。

    Args:
        resource: 待检查的资源。

    Returns:
        必填字段填写情况。
    """
    if resource.resource_type == "costume":
        missing = [
            MissingRequiredField(path=def_["path"], label=def_["label"])
            for def_ in COSTUME_REQUIRED_FIELD_DEFS
            if _is_required_empty(_get_field_value_by_path(resource, def_["path"]))
        ]
        has_channel = bool(normalize_int(resource.drop.entry) or (resource.vendor is not None))
        if not has_channel:
            missing.append(
                MissingRequiredField(path="drop", label="获取渠道（掉落或商人至少一个）")
            )
        return RequiredFieldsReport(missing=missing, ok=not missing)
    if resource.resource_type == "item":
        missing = [
            MissingRequiredField(path=def_["path"], label=def_["label"])
            for def_ in ITEM_REQUIRED_FIELD_DEFS
            if _is_required_empty(_get_field_value_by_path(resource, def_["path"]))
        ]
        return RequiredFieldsReport(missing=missing, ok=not missing)
    if resource.resource_type != "mount":
        return RequiredFieldsReport(missing=[], ok=True)

    missing = [
        MissingRequiredField(path=def_["path"], label=def_["label"])
        for def_ in REQUIRED_FIELD_DEFS
        if _is_required_empty(_get_field_value_by_path(resource, def_["path"]))
    ]
    return RequiredFieldsReport(missing=missing, ok=not missing)


def _is_required_empty(value: Any) -> bool:
    """判定必填字段是否为空。

    与前端 isRequiredEmpty 一致：None、0、空字符串均视为空。
    """
    if value is None:
        return True
    if isinstance(value, bool):
        return False
    if isinstance(value, int | float):
        return value == 0
    if isinstance(value, str):
        return not value.strip()
    return False


def _get_field_value_by_path(resource: Resource, path: str) -> Any:
    """按点号路径读取资源字段值。"""
    current: Any = resource
    for key in path.split("."):
        if isinstance(current, dict):
            current = current.get(key)
        elif hasattr(current, key):
            current = getattr(current, key)
        else:
            return None
    return current


def format_duplicate_issue(issue: DuplicateIdIssue) -> str:
    """将重复问题格式化为人类可读字符串。"""
    names = [f"{resource_id:04d}-{slug}" for resource_id, slug in issue.resources]
    return f"重复 ID: {issue.field.path}={issue.value} 出现在 {', '.join(names)}"


def relationship_checks_to_out(
    checks: Sequence[RelationshipCheck],
) -> list[RelationshipCheckOut]:
    """把关联校验结果转换为 API 响应模型。

    Args:
        checks: check_mount_relationships / check_resource_relationships 的结果。

    Returns:
        可直接序列化的关联校验条目。
    """
    return [
        RelationshipCheckOut(
            rule=RelationshipRuleOut(
                key=check.rule.key,
                name=check.rule.name,
                description=check.rule.description,
                mode=check.rule.mode,
                fields=[
                    RelationshipFieldOut(
                        source=field["source"],
                        table=field["table"],
                        field=field["field"],
                        expected=field.get("expected"),
                    )
                    for field in check.rule.fields
                ],
            ),
            status=check.status,  # type: ignore[arg-type]
            values=[
                RelationshipFieldOut(
                    source=value.source,
                    table=value.table,
                    field=value.field,
                    value=value.value,
                    expected=value.expected,
                )
                for value in check.values
            ],
            common_value=check.common_value,
        )
        for check in checks
    ]


def resource_key(resource: Resource) -> tuple[int, str]:
    """资源的全局唯一 key：(id, slug)；slug 为模型目录名，变装原生款回落目标名。"""
    return (resource.id, resource_slug(resource))


def _duplicate_resource_out(
    resource_by_key: dict[tuple[int, str], Resource],
    key: tuple[int, str],
) -> DuplicateResourceOut:
    """按资源 key 构造冲突方条目；找不到资源时回落 key 自身。"""
    resource_id, slug = key
    resource = resource_by_key.get(key)
    if resource is None:
        return DuplicateResourceOut(
            id=resource_id, resource_type="mount", model_folder=slug, name=None
        )
    return DuplicateResourceOut(
        id=resource_id,
        resource_type=resource.resource_type,
        model_folder=resource.model_folder,
        name=resource.official_db.name,
    )


def duplicate_issues_to_out(
    issues: Sequence[DuplicateIdIssue],
    resources: Sequence[Resource],
) -> list[DuplicateIssueOut]:
    """把重复 ID 问题转换为 API 响应模型。

    Args:
        issues: check_duplicate_resource_ids 的结果。
        resources: 全部资源，用于补齐冲突资源的名称与类型。

    Returns:
        可直接序列化的重复 ID 条目。
    """
    resource_by_key = {resource_key(r): r for r in resources}
    return [
        DuplicateIssueOut(
            field=issue.field.path,
            value=issue.value,
            resources=[_duplicate_resource_out(resource_by_key, key) for key in issue.resources],
        )
        for issue in issues
    ]


def build_duplicate_issue_map(
    resources: list[Resource],
    issues: list[DuplicateIdIssue],
) -> dict[tuple[int, str], list[dict[str, Any]]]:
    """将重复问题按资源 key 分组，并过滤掉自身。

    供列表接口在每行资源上挂载 duplicate_issues 视图数据。
    """
    resource_by_key = {resource_key(r): r for r in resources}
    mapping: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for issue in issues:
        for res_key in issue.resources:
            conflicts = []
            for other_key in issue.resources:
                if other_key == res_key:
                    continue
                other_resource = resource_by_key.get(other_key)
                conflicts.append(
                    {
                        "id": other_key[0],
                        "resource_type": other_resource.resource_type
                        if other_resource
                        else "mount",
                        "model_folder": other_resource.model_folder
                        if other_resource
                        else other_key[1],
                        "name": other_resource.official_db.name if other_resource else None,
                    }
                )
            mapping.setdefault(res_key, []).append(
                {
                    "field": issue.field.path,
                    "value": issue.value,
                    "resources": conflicts,
                }
            )
    return mapping
