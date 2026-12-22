"""资源跨数据源关联校验引擎：通用字段比对规则与坐骑 / 宠物规则表。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, NotRequired, TypedDict

from app.schemas.resource import Costume, Resource

RelationshipMode = Literal["equal", "expected", "forbidden", "allowed"]


class RelationshipFieldSpec(TypedDict):
    """关联规则涉及的一个字段。

    expected 为固定目标值（expected / forbidden 规则），allowed 为允许取值集合（allowed 规则）。
    """

    source: Literal["dbc", "db"]
    table: str
    field: str
    expected: NotRequired[int]
    allowed: NotRequired[list[int]]


@dataclass
class RelationshipField:
    """规则涉及的一个字段及其在资源上的取值。"""

    source: Literal["dbc", "db"]
    table: str
    field: str
    value: Any
    expected: int | None = None
    allowed: list[int] | None = None


@dataclass
class RelationshipRule:
    """一条跨表一致性规则。

    mode 决定判定方式：equal（缺省）要求字段取值互等；expected 要求各字段等于
    expected；forbidden 要求字段不得等于 expected；allowed 要求字段取值在
    allowed 允许集合内。
    """

    key: str
    name: str
    description: str
    fields: list[RelationshipFieldSpec]
    mode: RelationshipMode = "equal"


@dataclass
class RelationshipCheck:
    """一次规则检查的结果：status 为 ok / mismatch / missing。"""

    rule: RelationshipRule
    status: str
    values: list[RelationshipField]
    common_value: Any


def _spec(
    source: Literal["dbc", "db"],
    table: str,
    field: str,
    expected: int | None = None,
    allowed: list[int] | None = None,
) -> RelationshipFieldSpec:
    """构造关联规则的字段引用。"""
    spec: RelationshipFieldSpec = {"source": source, "table": table, "field": field}
    if expected is not None:
        spec["expected"] = expected
    if allowed is not None:
        spec["allowed"] = list(allowed)
    return spec


def with_expected(rule: RelationshipRule, expected: int) -> RelationshipRule:
    """返回 expected 模式的规则副本：规则内各字段都要求等于同一固定目标值。"""
    return RelationshipRule(
        key=rule.key,
        name=rule.name,
        description=rule.description,
        mode="expected",
        fields=[
            _spec(field["source"], field["table"], field["field"], expected=expected)
            for field in rule.fields
        ],
    )


MOUNT_RELATIONSHIPS: list[RelationshipRule] = [
    RelationshipRule(
        key="spell_item",
        name="Spell ↔ Item",
        description="法术 ID 必须与 item_template.spellid_2 一致",
        fields=[
            {"source": "dbc", "table": "spell", "field": "id"},
            {"source": "db", "table": "item_template", "field": "spellid_2"},
        ],
    ),
    RelationshipRule(
        key="model_display",
        name="Model → Display",
        description="CreatureModelData.ID 必须与 CreatureDisplayInfo.ModelID 一致",
        fields=[
            {"source": "dbc", "table": "creature_model_data", "field": "id"},
            {"source": "dbc", "table": "creature_display_info", "field": "model_id"},
        ],
    ),
    RelationshipRule(
        key="display_template_info",
        name="Display ↔ ModelInfo",
        description="CreatureDisplayInfo.ID 必须与 creature_model_info.display_id 一致",
        fields=[
            {"source": "dbc", "table": "creature_display_info", "field": "id"},
            {"source": "db", "table": "creature_model_info", "field": "display_id"},
        ],
    ),
    RelationshipRule(
        key="entry_visual",
        name="Entry ↔ Visual",
        description="creature_template.entry 必须与 spell.visual_id 一致",
        fields=[
            {"source": "db", "table": "creature_template", "field": "entry"},
            {"source": "dbc", "table": "spell", "field": "visual_id"},
        ],
    ),
]


def normalize_int(value: Any) -> int | None:
    """把取值宽松归一化为 int；无法转换时返回 None。"""
    if value is None or value == "":
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    try:
        return int(str(value))
    except (ValueError, TypeError):
        return None


def get_field_value(
    resource: Resource,
    source: str,
    table: str,
    field: str,
) -> Any:
    """按 (source, table, field) 读取资源字段值；变装参数块特殊映射顶层 costume。"""
    # 变装参数块落 world 库 costume 表，但在 YAML 中是顶层 costume 字段而非 db 子表
    if source == "db" and table == "costume":
        if isinstance(resource, Costume) and resource.costume is not None:
            return resource.costume.model_dump().get(field)
        return None
    source_data = getattr(resource, source, {})
    if hasattr(source_data, "model_dump"):
        source_data = source_data.model_dump()
    table_data = source_data.get(table, {}) if isinstance(source_data, dict) else {}
    return table_data.get(field)


def _evaluate_equal(values: list[Any], expected: int | None) -> tuple[str, Any]:
    """Equal 规则：所有已填字段互等（或等于外部期望值）。"""
    normalized = [normalize_int(v.value) for v in values]
    present = [v for v in normalized if v is not None]
    if len(present) == len(values):
        target = expected if expected is not None else present[0]
        status = "ok" if all(v == target for v in present) else "mismatch"
        return status, target if status == "ok" else None
    if len(present) > 1:
        first = expected if expected is not None else present[0]
        all_match = all(v == first for v in present)
        return ("missing" if all_match else "mismatch"), (first if all_match else None)
    return "missing", None


def _evaluate_expected(values: list[RelationshipField]) -> tuple[str, Any]:
    """Expected 规则：每个字段都须等于自己的固定目标值。"""
    targets = [v.expected for v in values]
    normalized = [normalize_int(v.value) for v in values]
    if any(
        value is not None and target is not None and value != target
        for value, target in zip(normalized, targets, strict=True)
    ):
        return "mismatch", None
    if any(value is None for value in normalized):
        distinct_targets = {t for t in targets if t is not None}
        shared = next(iter(distinct_targets)) if len(distinct_targets) == 1 else None
        return "missing", shared if len([n for n in normalized if n is not None]) > 0 else None
    distinct_targets = {t for t in targets if t is not None}
    shared = next(iter(distinct_targets)) if len(distinct_targets) == 1 else None
    return "ok", shared


def _evaluate_forbidden(values: list[RelationshipField]) -> tuple[str, Any]:
    """Forbidden 规则：字段不得等于固定目标值。"""
    normalized = [normalize_int(v.value) for v in values]
    if any(
        value is not None and target is not None and value == target
        for value, target in zip(normalized, [v.expected for v in values], strict=True)
    ):
        return "mismatch", None
    if any(value is None for value in normalized):
        return "missing", None
    return "ok", None


def _evaluate_allowed(values: list[RelationshipField]) -> tuple[str, Any]:
    """Allowed 规则：每个字段取值须落在自己的允许集合内。"""
    normalized = [normalize_int(v.value) for v in values]
    if any(
        value is not None and allowed is not None and value not in allowed
        for value, allowed in zip(normalized, [v.allowed for v in values], strict=True)
    ):
        return "mismatch", None
    if any(value is None for value in normalized):
        return "missing", None
    return "ok", None


def _run_relationship_rules(
    resource: Resource,
    rules: list[RelationshipRule],
    expected_by_key: dict[str, int] | None = None,
) -> list[RelationshipCheck]:
    """按规则表逐条检查跨数据源关联。

    Args:
        resource: 待检查的资源。
        rules: 规则表；判定语义由 rule.mode 决定（equal / expected / forbidden / allowed）。
        expected_by_key: 规则 key → equal 规则的外部目标值；命中时各字段须等于该值，
            缺省按规则内字段互相比对。
    """
    results: list[RelationshipCheck] = []
    for rule in rules:
        values = [
            RelationshipField(
                source=field["source"],
                table=field["table"],
                field=field["field"],
                value=get_field_value(
                    resource,
                    field["source"],
                    field["table"],
                    field["field"],
                ),
                expected=field.get("expected"),
                allowed=field.get("allowed"),
            )
            for field in rule.fields
        ]
        if rule.mode == "expected":
            status, common_value = _evaluate_expected(values)
        elif rule.mode == "forbidden":
            status, common_value = _evaluate_forbidden(values)
        elif rule.mode == "allowed":
            status, common_value = _evaluate_allowed(values)
        else:
            status, common_value = _evaluate_equal(values, (expected_by_key or {}).get(rule.key))

        results.append(
            RelationshipCheck(
                rule=rule,
                status=status,
                values=values,
                common_value=common_value,
            )
        )
    return results


def check_mount_relationships(resource: Resource) -> list[RelationshipCheck]:
    """检查坐骑资源的跨数据源关联关系。"""
    return _run_relationship_rules(resource, MOUNT_RELATIONSHIPS)


# 宠物共享坐骑的召唤链路三组关联；无 entry↔visual 载具链路。
PET_RELATIONSHIPS: list[RelationshipRule] = [
    rule
    for rule in MOUNT_RELATIONSHIPS
    if rule.key in ("spell_item", "model_display", "display_template_info")
]


def check_pet_relationships(resource: Resource) -> list[RelationshipCheck]:
    """检查宠物资源的跨数据源关联关系。"""
    return _run_relationship_rules(resource, PET_RELATIONSHIPS)
