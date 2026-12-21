"""资源跨数据源关联校验引擎：通用字段比对规则与坐骑 / 宠物规则表。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, TypedDict

from app.schemas.resource import Costume, Resource


class RelationshipFieldSpec(TypedDict):
    """关联规则涉及的一个字段。"""

    source: Literal["dbc", "db"]
    table: str
    field: str


@dataclass
class RelationshipField:
    """规则涉及的一个字段及其在资源上的取值。"""

    source: Literal["dbc", "db"]
    table: str
    field: str
    value: Any


@dataclass
class RelationshipRule:
    """一条跨表一致性规则：若干字段应取相同值。"""

    key: str
    name: str
    description: str
    fields: list[RelationshipFieldSpec]


@dataclass
class RelationshipCheck:
    """一次规则检查的结果：status 为 ok / mismatch / missing。"""

    rule: RelationshipRule
    status: str
    values: list[RelationshipField]
    common_value: Any


def _spec(source: str, table: str, field: str) -> RelationshipFieldSpec:
    """构造关联规则的字段引用。"""
    return {"source": source, "table": table, "field": field}  # type: ignore[typeddict-item]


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


def _run_relationship_rules(
    resource: Resource,
    rules: list[RelationshipRule],
    expected_by_key: dict[str, int] | None = None,
) -> list[RelationshipCheck]:
    """按规则表逐条检查跨数据源关联。

    Args:
        resource: 待检查的资源。
        rules: 规则表；字段间应取相同值。
        expected_by_key: 规则 key → 固定目标值（如变装 ID 公式）；命中时各字段须等于该值，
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
            )
            for field in rule.fields
        ]
        normalized = [normalize_int(v.value) for v in values]
        present = [v for v in normalized if v is not None]
        expected = (expected_by_key or {}).get(rule.key)

        status = "missing"
        common_value: Any = None
        if len(present) == len(values):
            target = expected if expected is not None else present[0]
            status = "ok" if all(v == target for v in present) else "mismatch"
            common_value = target if status == "ok" else None
        elif len(present) > 1:
            first = expected if expected is not None else present[0]
            all_match = all(v == first for v in present)
            status = "missing" if all_match else "mismatch"
            common_value = first if all_match else None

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
