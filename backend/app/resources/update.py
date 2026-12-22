"""资源字段更新服务。

负责把 ResourceUpdateRequest 的「部分更新」语义合并到资源对象上：
仅处理请求中显式提供的字段（model_fields_set），按资源类型门控，
并在落盘前执行全局重复 ID 校验。

合并按字段分组：顶层直写字段走 ``_FIELD_RULES`` 规则表（字段名 / 目标子对象 /
允许的资源类型 / 假值回落），掉落、DBC、DB 模板各有专用 ``_apply_*``；
各组互不依赖，先后顺序无关。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.resources.store import list_resources, load_resource, save_resource
from app.resources.validation import check_duplicate_resource_ids
from app.schemas.dbc import CreatureDisplayInfo, CreatureModelData, Spell
from app.schemas.dbc import Item as DbcItemRecord
from app.schemas.resource import AddedStatus, Costume, DebugStatus, Item, Resource, VendorInfo
from app.schemas.resource_update import (
    CostumeUpdate,
    DropUpdate,
    ResourceUpdateRequest,
    VendorUpdate,
)
from app.schemas.sql import CreatureTemplate, ItemTemplate


class ResourceNotFoundError(Exception):
    """资源不存在。"""

    def __init__(self, resource_type: str, resource_id: int) -> None:
        self.resource_type = resource_type
        self.resource_id = resource_id
        super().__init__(f"未找到 {resource_type} ID={resource_id}")


class DuplicateResourceIdError(Exception):
    """更新会引入与其他资源的全局唯一 ID 冲突。"""

    def __init__(self, issues: list[dict[str, Any]]) -> None:
        self.issues = issues
        super().__init__("duplicate_id")


# ---------------------------------------------------------------------------
# DBC 块字段值归一化：前端表单可能把数值以字符串送来，按字段类型转回。
# ---------------------------------------------------------------------------

_MODEL_DATA_FLOAT_FIELDS = frozenset(
    {"model_scale", "collision_width", "collision_height", "mount_height"}
)
_MODEL_DATA_INT_FIELDS = frozenset({"id", "flags"})
_DISPLAY_INFO_FLOAT_FIELDS = frozenset({"scale", "creature_model_scale"})
_DISPLAY_INFO_INT_FIELDS = frozenset(
    {
        "id",
        "model_id",
        "sound_id",
        "extra_display_information_id",
        "opacity",
        "creature_model_alpha",
        "size_class",
        "blood_id",
        "npc_sound_id",
        "particle_color_id",
        "creature_geoset_data",
        "object_effect_package_id",
    }
)
_ValueCast = tuple[tuple[frozenset[str], Callable[[Any], Any]], ...]

_MODEL_DATA_CASTS: _ValueCast = (
    (_MODEL_DATA_INT_FIELDS, int),
    (_MODEL_DATA_FLOAT_FIELDS, float),
)
_DISPLAY_INFO_CASTS: _ValueCast = (
    (_DISPLAY_INFO_INT_FIELDS, int),
    (_DISPLAY_INFO_FLOAT_FIELDS, float),
)


def _cast_or_keep(casts: _ValueCast, key: str, value: Any) -> Any:
    """按字段所属类型转换；不可转换（ValueError/TypeError）时原样保留。"""
    for fields, cast in casts:
        if key in fields:
            try:
                return cast(value)
            except (ValueError, TypeError):
                return value
    return value


def _normalize_model_data_value(key: str, value: Any) -> Any:
    """归一化 creature_model_data 字段值类型。"""
    if value is None:
        return None
    if key == "model_name":
        return str(value)
    return _cast_or_keep(_MODEL_DATA_CASTS, key, value)


def _normalize_display_info_value(key: str, value: Any) -> Any:
    """归一化 creature_display_info 字段值类型（空串视为未填）。"""
    if value is None or value == "":
        return None
    return _cast_or_keep(_DISPLAY_INFO_CASTS, key, value)


# ---------------------------------------------------------------------------
# 顶层直写字段规则表
# ---------------------------------------------------------------------------

_MOUNT_ONLY = frozenset({"mount"})
_PET_AND_NPC = frozenset({"pet", "npc"})
_COSTUME_ONLY = frozenset({"costume"})
_ITEM_ONLY = frozenset({"item"})
# 有 subtype 字段的类型（物品没有该字段）
_SUBTYPE_TYPES = frozenset({"mount", "pet", "npc", "costume"})
# 假值回落表意：``fallback`` 为该哨兵时请求值原样写入（含 None），否则 ``value or fallback``。
_DIRECT = object()


@dataclass(frozen=True)
class _FieldRule:
    """顶层请求字段的写入规则。

    Attributes:
        name: 请求体与目标对象上的同名属性。
        owner: 目标对象在资源上的属性名；空串表示资源本体。
        types: 允许写入的资源类型；None 表示不限。
        fallback: 请求值为假值时写入的替代值；``_DIRECT`` 表示原样写入。
    """

    name: str
    owner: str = ""
    types: frozenset[str] | None = None
    fallback: Any = _DIRECT


_FIELD_RULES: tuple[_FieldRule, ...] = (
    _FieldRule("name", owner="official_db"),
    _FieldRule("icon_name", owner="official_db"),
    _FieldRule("spell_icon_name", owner="official_db"),
    _FieldRule("spell_wowhead_url", owner="official_db"),
    _FieldRule("item_wowhead_url", owner="official_db"),
    _FieldRule("notes", fallback=None),
    _FieldRule("mount_type", types=_MOUNT_ONLY),
    _FieldRule("star_rating", types=_MOUNT_ONLY),
    _FieldRule("subtype", types=_SUBTYPE_TYPES),
    _FieldRule("special_features", types=_MOUNT_ONLY, fallback=[]),
    _FieldRule("vehicle", types=_MOUNT_ONLY),
    _FieldRule("rarity", types=_PET_AND_NPC),
    _FieldRule("pet_type", types=frozenset({"pet"})),
    _FieldRule("npc_type", types=frozenset({"npc"})),
    _FieldRule("costume_type", types=_COSTUME_ONLY),
    _FieldRule("item_type", types=_ITEM_ONLY),
    _FieldRule("external_sql_owner", types=_ITEM_ONLY),
    _FieldRule("tags", fallback=[]),
    _FieldRule("debug_status", fallback=DebugStatus.PENDING),
    _FieldRule("added_status", fallback=AddedStatus.NOT_ADDED),
)


def _apply_field_rules(resource: Resource, body: ResourceUpdateRequest) -> None:
    """按规则表写入请求中显式提供的顶层字段。"""
    for rule in _FIELD_RULES:
        if rule.name not in body.model_fields_set:
            continue
        if rule.types is not None and resource.resource_type not in rule.types:
            continue
        value = getattr(body, rule.name)
        if rule.fallback is not _DIRECT:
            value = value or rule.fallback
        target = getattr(resource, rule.owner) if rule.owner else resource
        setattr(target, rule.name, value)


def _apply_drop(resource: Resource, body: ResourceUpdateRequest) -> None:
    """掉落挂点按 DropUpdate 自身的 fields_set 做二级部分更新。"""
    if "drop" not in body.model_fields_set or body.drop is None:
        return
    for field in DropUpdate.model_fields:
        if field in body.drop.model_fields_set:
            setattr(resource.drop, field, getattr(body.drop, field))


def _apply_costume(resource: Resource, body: ResourceUpdateRequest) -> None:
    """变装参数块按 CostumeUpdate 自身的 fields_set 做二级部分更新。"""
    if (
        not isinstance(resource, Costume)
        or "costume" not in body.model_fields_set
        or body.costume is None
    ):
        return
    for field in CostumeUpdate.model_fields:
        if field in body.costume.model_fields_set:
            setattr(resource.costume, field, getattr(body.costume, field))


def _apply_vendor(resource: Resource, body: ResourceUpdateRequest) -> None:
    """商人货架：已有时二级部分更新，没有时以请求中显式给出的字段新建。"""
    if (
        not isinstance(resource, Costume)
        or "vendor" not in body.model_fields_set
        or body.vendor is None
    ):
        return
    if resource.vendor is None:
        resource.vendor = VendorInfo(**body.vendor.model_dump(exclude_unset=True))
        return
    for field in VendorUpdate.model_fields:
        if field in body.vendor.model_fields_set:
            setattr(resource.vendor, field, getattr(body.vendor, field))


def _merge_nested_block(
    existing: Any, update: Any, *, immutable: tuple[str, ...], normalize: Callable[[str, Any], Any]
) -> dict[str, Any]:
    """把块级更新的非只读键并入现值（保留请求未携带的键），值经 normalize 归一化。"""
    merged = dict(existing.model_dump())
    for key, value in (update.model_dump() if update is not None else {}).items():
        if key not in immutable:
            merged[key] = normalize(key, value)
    return merged


def _apply_item_blocks(resource: Resource, body: ResourceUpdateRequest) -> None:
    """物品渠道与容器内容物：整表替换（请求为 None 时回落空列表）。"""
    if not isinstance(resource, Item):
        return
    if "acquisition" in body.model_fields_set:
        resource.acquisition = list(body.acquisition or [])
    if "contents" in body.model_fields_set:
        resource.contents = list(body.contents or [])


def _apply_dbc(resource: Resource, body: ResourceUpdateRequest) -> None:
    """DBC 四件套：item/spell 整块替换，creature_model_data/creature_display_info 键级合并。"""
    provided = body.model_fields_set
    if "dbc_item" in provided:
        resource.dbc.item = body.dbc_item or DbcItemRecord()
    if "dbc_spell" in provided:
        resource.dbc.spell = body.dbc_spell or Spell()
    if "dbc_creature_model_data" in provided:
        merged = _merge_nested_block(
            resource.dbc.creature_model_data,
            body.dbc_creature_model_data,
            immutable=("id",),
            normalize=_normalize_model_data_value,
        )
        resource.dbc.creature_model_data = CreatureModelData(**merged)
    if "dbc_creature_display_info" in provided:
        merged = _merge_nested_block(
            resource.dbc.creature_display_info,
            body.dbc_creature_display_info,
            immutable=("id", "model_id"),
            normalize=_normalize_display_info_value,
        )
        resource.dbc.creature_display_info = CreatureDisplayInfo(**merged)


def _apply_db_templates(resource: Resource, body: ResourceUpdateRequest) -> None:
    """DB 模板整块替换（请求为 None 时回落默认空模板）。"""
    if "db_item_template" in body.model_fields_set:
        resource.db.item_template = body.db_item_template or ItemTemplate()
    if "db_creature_template" in body.model_fields_set:
        resource.db.creature_template = body.db_creature_template or CreatureTemplate()


# 类型专属块：请求体里哪些块属于哪种资源类型（块内部仍按自身 fields_set 二级部分更新）
_TYPE_BLOCK_APPLIERS: dict[str, tuple[Callable[[Resource, ResourceUpdateRequest], None], ...]] = {
    "costume": (_apply_costume, _apply_vendor),
    "item": (_apply_item_blocks,),
}


def _apply_type_blocks(resource: Resource, body: ResourceUpdateRequest) -> None:
    """按资源类型分派专属块（未登记的块类型不再被任何类型接收）。"""
    for applier in _TYPE_BLOCK_APPLIERS.get(resource.resource_type, ()):
        applier(resource, body)


def _ensure_unique_ids(resource: Resource) -> None:
    """与其他全部资源比对全局唯一 ID，冲突即拒绝落盘。

    跨类型比对：坐骑 / 变装的 CMD、CDI、物品段不得相撞。
    """
    others = [
        r
        for r in list_resources()
        if not (r.resource_type == resource.resource_type and r.id == resource.id)
    ]
    issues = check_duplicate_resource_ids([*others, resource], focus_resource=resource)
    if issues:
        raise DuplicateResourceIdError(
            [
                {
                    "field": issue.field.path,
                    "value": issue.value,
                    "resources": [f"{other_id:04d}-{slug}" for other_id, slug in issue.resources],
                }
                for issue in issues
            ]
        )


def update_resource_fields(
    resource_type: str,
    resource_id: int,
    body: ResourceUpdateRequest,
) -> Resource:
    """按部分更新语义合并字段并落盘。

    Raises:
        ResourceNotFoundError: 资源不存在。
        DuplicateResourceIdError: 更新后与其他资源存在全局唯一 ID 冲突。
        ValidationError: 合并后的资源不满足 schema（如词表外的类型值）。
    """
    resource = load_resource(resource_type, resource_id)
    if not resource:
        raise ResourceNotFoundError(resource_type, resource_id)

    _apply_field_rules(resource, body)
    _apply_drop(resource, body)
    _apply_type_blocks(resource, body)
    _apply_dbc(resource, body)
    _apply_db_templates(resource, body)
    # setattr 路径不触发 pydantic 校验：落盘前整体重验，避免写出加载时会报错的 YAML
    resource = type(resource).model_validate(resource.model_dump(by_alias=True))
    _ensure_unique_ids(resource)

    save_resource(resource)
    return resource
