"""物品校验：ID 段、item_template 显式字段、渠道与内容物规则（docs/arch/09 §三校验 1–6）。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.core.paths import wow_dbc_dir
from app.dbc.constants import CUSTOM_ITEM_MIN_ENTRY
from app.dbc.reader import load_dbc_record_ids
from app.dbc.registry import ITEM as ITEM_DBC
from app.resources.relationships import (
    RelationshipCheck,
    RelationshipRule,
    _run_relationship_rules,
    _spec,
    normalize_int,
)
from app.schemas.item import LootAcquisition, QuestRewardAcquisition
from app.schemas.resource import Item, Resource
from app.schemas.sql import ItemTemplate

ITEM_REQUIRED_FIELD_DEFS: list[dict[str, str]] = [
    {"path": "dbc.item.id", "label": "DBC 物品 ID"},
    {"path": "dbc.item.display_id", "label": "物品图标 DisplayInfo"},
    {"path": "db.item_template.entry", "label": "物品 entry"},
    {"path": "db.item_template.name", "label": "物品名称"},
]

# docs/arch/09 §2.2：ItemTemplate 的缺省值是坐骑画像，物品 YAML 必须显式写全这些字段。
ITEM_EXPLICIT_TEMPLATE_FIELDS: tuple[str, ...] = (
    "class_",
    "subclass",
    "spellid_1",
    "spelltrigger_1",
    "spellcharges_1",
    "spellcooldown_1",
    "spellcategory_1",
    "spellcategorycooldown_1",
    "Quality",
    "BuyPrice",
    "SellPrice",
    "ItemLevel",
    "RequiredLevel",
    "RequiredSkill",
    "RequiredSkillRank",
    "bonding",
    "Material",
    "sheath",
    "stackable",
    "description",
    "Flags",
)

_CHANCE_MAX = 100.0

# docs/arch/09 §三：物品不复用坐骑 / 变装的掉落与生物块，非默认值即报 error。
_NON_ITEM_BLOCKS: tuple[tuple[str, str], ...] = (
    ("drop", "drop"),
    ("dbc.spell", "dbc.spell"),
    ("dbc.creature_model_data", "dbc.creature_model_data"),
    ("dbc.creature_display_info", "dbc.creature_display_info"),
    ("db.creature_template", "db.creature_template"),
    ("db.creature_model_info", "db.creature_model_info"),
)

_ITEM_RULES: list[RelationshipRule] = [
    RelationshipRule(
        key="entry_formula",
        name="Entry ↔ Item",
        description="item_template.entry 必须与 Item.dbc ID 一致",
        fields=[_spec("db", "item_template", "entry"), _spec("dbc", "item", "id")],
    ),
    RelationshipRule(
        key="class_consistency",
        name="Class ↔ Item",
        description="item_template.class 必须与 Item.dbc class 一致",
        fields=[_spec("db", "item_template", "class_"), _spec("dbc", "item", "class_")],
    ),
    RelationshipRule(
        key="subclass_consistency",
        name="Subclass ↔ Item",
        description="item_template.subclass 必须与 Item.dbc subclass 一致",
        fields=[_spec("db", "item_template", "subclass"), _spec("dbc", "item", "subclass")],
    ),
    RelationshipRule(
        key="display_icon",
        name="Display ↔ Icon",
        description="item_template.displayid 必须与 Item.dbc DisplayInfoID 一致",
        fields=[_spec("db", "item_template", "displayid"), _spec("dbc", "item", "display_id")],
    ),
]


@dataclass(frozen=True)
class ItemRuleIssue:
    """物品规则问题（关系引擎之外的校验结果）。"""

    severity: Literal["error", "warning"]
    code: str
    message: str


def check_item_relationships(resource: Resource) -> list[RelationshipCheck]:
    """检查物品资源的跨表一致性（entry / class / subclass / display）。"""
    if not isinstance(resource, Item):
        return []
    return _run_relationship_rules(resource, _ITEM_RULES)


def _item_dbc_ids(id_cache: dict[str, set[int]] | None) -> set[int]:
    """Item.dbc 全部记录 ID（经调用方缓存复用，文件缺失返回空集）。"""
    cache = id_cache if id_cache is not None else {}
    if ITEM_DBC.name not in cache:
        cache[ITEM_DBC.name] = load_dbc_record_ids(wow_dbc_dir() / ITEM_DBC.name)
    return cache[ITEM_DBC.name]


def check_item_rules(
    resource: Resource,
    peers: Sequence[Resource] = (),
    id_cache: dict[str, set[int]] | None = None,
) -> list[ItemRuleIssue]:
    """检查物品专属规则（docs/arch/09 §三校验 1–6 中关系引擎之外的部分）。

    Args:
        resource: 待检查资源；非 item 返回空列表。
        peers: 其它资源，用于任务奖励槽位跨物品重复声明检查。
        id_cache: DBC 文件名 → 已占用 ID 集合缓存（contents 物品存在性）。

    Returns:
        问题列表（error 阻断预览 / 发布，warning 仅提示）。
    """
    if not isinstance(resource, Item):
        return []
    issues: list[ItemRuleIssue] = []
    issues.extend(_entry_floor_issues(resource))
    issues.extend(_template_field_issues(resource.db.item_template))
    issues.extend(_content_shape_issues(resource))
    issues.extend(_content_entry_issues(resource, id_cache))
    issues.extend(_acquisition_issues(resource, peers))
    issues.extend(_non_item_block_issues(resource))
    return issues


def _entry_floor_issues(resource: Item) -> list[ItemRuleIssue]:
    """校验 1：entry / Item.dbc ID 须在自定义物品段。"""
    candidates = (
        ("item_template.entry", resource.db.item_template.entry),
        ("dbc.item.id", resource.dbc.item.id),
    )
    issues: list[ItemRuleIssue] = []
    for label, raw in candidates:
        value = normalize_int(raw)
        if value is not None and value < CUSTOM_ITEM_MIN_ENTRY:
            issues.append(
                ItemRuleIssue(
                    severity="error",
                    code="entry_below_custom_min",
                    message=f"{label}={value} 低于自定义物品下界 {CUSTOM_ITEM_MIN_ENTRY}",
                )
            )
    return issues


def _template_field_issues(template: ItemTemplate) -> list[ItemRuleIssue]:
    """校验 2：§2.2 显式字段（缺省为坐骑画像，缺失会写出错误默认值）。"""
    missing = [
        name for name in ITEM_EXPLICIT_TEMPLATE_FIELDS if name not in template.model_fields_set
    ]
    if not missing:
        return []
    display = ", ".join(name.rstrip("_") for name in missing)
    return [
        ItemRuleIssue(
            severity="error",
            code="template_fields_missing",
            message=(
                f"item_template 缺显式字段：{display}"
                "（ItemTemplate 缺省为坐骑画像，须按 docs/arch/09 §2.2 显式写全）"
            ),
        )
    ]


def _content_shape_issues(resource: Item) -> list[ItemRuleIssue]:
    """校验 3：contents 与 item_type / acquisition 一致性。"""
    issues: list[ItemRuleIssue] = []
    has_contents = bool(resource.contents)
    if has_contents and resource.item_type != "容器":
        current = resource.item_type or "未填"
        issues.append(
            ItemRuleIssue(
                severity="error",
                code="contents_require_container",
                message=f"contents 非空要求 item_type = 容器（当前：{current}）",
            )
        )
    if not resource.acquisition and not has_contents:
        issues.append(
            ItemRuleIssue(
                severity="warning",
                code="no_acquisition_channel",
                message="未声明获取渠道（acquisition 与 contents 均为空）",
            )
        )
    return issues


def _content_entry_issues(
    resource: Item, id_cache: dict[str, set[int]] | None
) -> list[ItemRuleIssue]:
    """校验 4：contents 引用、概率与数量。"""
    if not resource.contents:
        return []
    issues: list[ItemRuleIssue] = []
    dbc_ids = _item_dbc_ids(id_cache)
    if not dbc_ids:
        issues.append(
            ItemRuleIssue(
                severity="warning",
                code="item_dbc_unavailable",
                message=f"未找到 {ITEM_DBC.name}（data/wow-dbc），跳过 contents 物品存在性校验",
            )
        )
    for index, content in enumerate(resource.contents):
        if not 0 <= content.chance <= _CHANCE_MAX:
            issues.append(
                ItemRuleIssue(
                    severity="error",
                    code="content_chance_range",
                    message=f"contents[{index}].chance={content.chance} 超出 0–100",
                )
            )
        if content.min_count > content.max_count:
            issues.append(
                ItemRuleIssue(
                    severity="error",
                    code="content_count_range",
                    message=(
                        f"contents[{index}] min_count={content.min_count} "
                        f"> max_count={content.max_count}"
                    ),
                )
            )
        if dbc_ids and content.item not in dbc_ids:
            issues.append(
                ItemRuleIssue(
                    severity="error",
                    code="content_item_missing",
                    message=f"contents[{index}].item={content.item} 不存在于 {ITEM_DBC.name}",
                )
            )
    return issues


def _acquisition_issues(resource: Item, peers: Sequence[Resource]) -> list[ItemRuleIssue]:
    """校验 5：渠道冲突（同一 loot 挂点 / 同一任务奖励槽位重复声明）。"""
    issues: list[ItemRuleIssue] = []
    seen_loot: set[tuple[str, int]] = set()
    seen_quest: set[tuple[int, int]] = set()
    for channel in resource.acquisition:
        if isinstance(channel, LootAcquisition):
            loot_key = (channel.source, channel.entry)
            if loot_key in seen_loot:
                issues.append(
                    ItemRuleIssue(
                        severity="error",
                        code="loot_channel_duplicate",
                        message=(
                            f"loot 渠道重复声明 {channel.source} entry={channel.entry}"
                            "（同一 (entry, item) 只允许一处）"
                        ),
                    )
                )
            seen_loot.add(loot_key)
        elif isinstance(channel, QuestRewardAcquisition):
            slot_key = (channel.quest_id, channel.slot)
            if slot_key in seen_quest:
                issues.append(
                    ItemRuleIssue(
                        severity="error",
                        code="quest_slot_duplicate",
                        message=(
                            f"quest_reward 重复声明 任务 {channel.quest_id} 槽位 {channel.slot}"
                        ),
                    )
                )
                continue
            seen_quest.add(slot_key)
            conflict = _quest_slot_peer_conflict(resource, channel, peers)
            if conflict is not None:
                issues.append(conflict)
    return issues


def _block_at(resource: Item, path: str) -> Any:
    """按点路径读取资源块（如 ``dbc.spell``）。"""
    block: Any = resource
    for part in path.split("."):
        block = getattr(block, part)
    return block


def _non_item_block_issues(resource: Item) -> list[ItemRuleIssue]:
    """坐骑 / 变装的掉落与生物块只认默认空值；写成非默认值即报错。"""
    issues: list[ItemRuleIssue] = []
    for label, path in _NON_ITEM_BLOCKS:
        block = _block_at(resource, path)
        if block.model_dump() != type(block)().model_dump():
            issues.append(
                ItemRuleIssue(
                    severity="error",
                    code="non_item_block",
                    message=(f"{label} 不属于物品资源（获取口径只认 acquisition），请移除该块"),
                )
            )
    return issues


def _quest_slot_peer_conflict(
    resource: Item,
    channel: QuestRewardAcquisition,
    peers: Sequence[Resource],
) -> ItemRuleIssue | None:
    """任务奖励槽位是否已被其它物品资源声明（本地 YAML 间一致性）。"""
    for other in peers:
        if not isinstance(other, Item) or (
            other.resource_type == resource.resource_type and other.id == resource.id
        ):
            continue
        for acq in other.acquisition:
            if (
                isinstance(acq, QuestRewardAcquisition)
                and acq.quest_id == channel.quest_id
                and acq.slot == channel.slot
            ):
                return ItemRuleIssue(
                    severity="error",
                    code="quest_slot_conflict",
                    message=(
                        f"任务 {channel.quest_id} 奖励槽 {channel.slot} "
                        f"已被 item #{other.id:04d} 声明"
                    ),
                )
    return None
