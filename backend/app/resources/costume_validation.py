"""变装校验：ID 段公式、物品口径与自定义模型链（docs/arch/08 §三校验 1–5）。"""

from __future__ import annotations

from app.resources.relationships import (
    RelationshipCheck,
    RelationshipField,
    RelationshipRule,
    _run_relationship_rules,
    _spec,
    get_field_value,
    normalize_int,
)
from app.schemas.resource import Costume, Resource

# 变装 ID 段（docs/arch/08 §2.4）：物品 entry = Item.dbc id = 97000 + 资源 id；
# 自定义模型 CMD = 120000 + id、CDI = 160000 + id；id 3 预留（97003 为外来孤儿行）。
COSTUME_ENTRY_BASE = 97000
COSTUME_CMD_BASE = 120000
COSTUME_CDI_BASE = 160000
COSTUME_RESERVED_IDS = frozenset({3})

# 变装物品口径（docs/arch/08 §2.1）：item_template 字段 → 固定值。
COSTUME_ITEM_SPEC: tuple[tuple[str, int], ...] = (
    ("spellid_1", 18282),
    ("spelltrigger_1", 0),
    ("spellcharges_1", 0),
    ("spellcooldown_1", -1),
    ("InventoryType", 0),
    ("Quality", 3),
)

# 变装导出时不会自动补默认值的必填字段（仅后端口径，前端不镜像）。
COSTUME_REQUIRED_FIELD_DEFS: list[dict[str, str]] = [
    {"path": "dbc.item.id", "label": "DBC 物品 ID"},
    {"path": "dbc.item.display_id", "label": "物品图标 DisplayInfo"},
    {"path": "db.item_template.entry", "label": "物品 entry"},
    {"path": "db.item_template.name", "label": "物品名称"},
    {"path": "costume.display_id", "label": "形态 Display ID"},
]

_COSTUME_ENTRY_RULE = RelationshipRule(
    key="entry_formula",
    name="Entry ↔ Item",
    description="item_template.entry 与 Item.dbc ID 必须一致，且都等于 97000 + 资源 id",
    fields=[
        _spec("db", "item_template", "entry"),
        _spec("dbc", "item", "id"),
    ],
)
_COSTUME_ICON_RULE = RelationshipRule(
    key="display_icon",
    name="Display ↔ Icon",
    description="item_template.displayid 必须与 Item.dbc DisplayInfoID 一致（一款一图）",
    fields=[
        _spec("db", "item_template", "displayid"),
        _spec("dbc", "item", "display_id"),
    ],
)
_COSTUME_DISPLAY_RULE = RelationshipRule(
    key="costume_display",
    name="Costume ↔ Display",
    description="costume.display_id 必须与 CreatureDisplayInfo.ID 一致（自定义模型 = 160000 + id）",
    fields=[
        _spec("db", "costume", "display_id"),
        _spec("dbc", "creature_display_info", "id"),
    ],
)
_COSTUME_CMD_RULE = RelationshipRule(
    key="cmd_formula",
    name="CMD 公式",
    description="CreatureModelData.ID 必须等于 120000 + 资源 id",
    fields=[_spec("dbc", "creature_model_data", "id")],
)
_COSTUME_MODEL_DISPLAY_RULE = RelationshipRule(
    key="model_display",
    name="Model → Display",
    description="CreatureModelData.ID 必须与 CreatureDisplayInfo.ModelID 一致",
    fields=[
        _spec("dbc", "creature_model_data", "id"),
        _spec("dbc", "creature_display_info", "model_id"),
    ],
)
_COSTUME_ITEM_SPEC_RULE = RelationshipRule(
    key="item_spec",
    name="物品规范",
    description="spellid_1=18282、spelltrigger_1=0、spellcharges_1=0、"
    "spellcooldown_1=-1、InventoryType=0、Quality=3（docs/arch/08 §2.1）",
    fields=[_spec("db", "item_template", name) for name, _ in COSTUME_ITEM_SPEC],
)
_COSTUME_RESERVED_RULE = RelationshipRule(
    key="reserved_id",
    name="预留 id",
    description="资源 id 3 预留不用：Item.dbc 97003 是无 YAML 的外来孤儿行",
    fields=[_spec("dbc", "item", "id")],
)


def _costume_item_spec_check(resource: Resource) -> RelationshipCheck:
    """逐字段对照变装物品口径的固定值；任一不符即 mismatch。"""
    values = [
        RelationshipField(
            source="db",
            table="item_template",
            field=name,
            value=get_field_value(resource, "db", "item_template", name),
        )
        for name, _ in COSTUME_ITEM_SPEC
    ]
    matched = all(
        normalize_int(value.value) == expected
        for value, (_, expected) in zip(values, COSTUME_ITEM_SPEC, strict=True)
    )
    return RelationshipCheck(
        rule=_COSTUME_ITEM_SPEC_RULE,
        status="ok" if matched else "mismatch",
        values=values,
        common_value=None,
    )


def check_costume_relationships(resource: Resource) -> list[RelationshipCheck]:
    """检查变装资源的 ID 公式、物品口径与自定义模型链（docs/arch/08 §三校验 1–5）。"""
    if not isinstance(resource, Costume):
        return []
    rules = [_COSTUME_ENTRY_RULE, _COSTUME_ICON_RULE]
    expected: dict[str, int] = {"entry_formula": COSTUME_ENTRY_BASE + resource.id}
    if resource.has_model:
        rules += [_COSTUME_DISPLAY_RULE, _COSTUME_CMD_RULE, _COSTUME_MODEL_DISPLAY_RULE]
        expected["costume_display"] = COSTUME_CDI_BASE + resource.id
        expected["cmd_formula"] = COSTUME_CMD_BASE + resource.id
    checks = _run_relationship_rules(resource, rules, expected)
    checks.append(_costume_item_spec_check(resource))
    if resource.id in COSTUME_RESERVED_IDS:
        checks.append(
            RelationshipCheck(
                rule=_COSTUME_RESERVED_RULE,
                status="mismatch",
                values=[
                    RelationshipField(
                        source="dbc",
                        table="item",
                        field="id",
                        value=get_field_value(resource, "dbc", "item", "id"),
                    )
                ],
                common_value=None,
            )
        )
    return checks
