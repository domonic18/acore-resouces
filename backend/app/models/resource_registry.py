"""资源类型注册表：资源类型 → 目录 / ORM / schema / 能力位的唯一真相源。

新增资源类型时只改本文件的 ``RESOURCE_SPECS``；目录名、缓存表映射、SQLite 扩展列、
权限码、预览 / 标注遍历与各域支持范围都从注册表派生，不再各写一份清单。
"""

from __future__ import annotations

import builtins
from dataclasses import dataclass
from typing import Any

from app.models.resource import Costume, Item, Mount, Npc, Pet
from app.schemas.resource import Costume as CostumeSchema
from app.schemas.resource import Item as ItemSchema
from app.schemas.resource import Mount as MountSchema
from app.schemas.resource import Npc as NpcSchema
from app.schemas.resource import Pet as PetSchema

# ResourceMixin 的公共列；ORM 表上其余列即该类型特有的 SQLite 扩展列。
_BASE_COLUMNS = frozenset(
    {"id", "model_folder", "preview_image", "debug_status", "added_status", "tags", "raw_yaml"}
)


@dataclass(frozen=True)
class ResourceSpec:
    """一种资源类型的静态描述。

    Attributes:
        type: 资源类型代码（YAML ``resource_type`` / API 路径参数）。
        plural: YAML 目录名与 SQLite 表名。
        label: 中文展示标签（SQL 注释 / 报告用）。
        schema_cls: YAML 解析用的 Pydantic 模型。
        orm_cls: SQLite 缓存表 ORM 模型。
        checks_duplicate_ids: 是否参与跨类型全局唯一 ID 重复检查。
        supports_patch: 是否支持补丁构建任务。
        supports_patch_preview: 是否支持补丁预检（``/api/patches/preview``）。
        releasable: 是否进入发布阵容范围。
        supports_flow: 是否提供生产流程状态（``/flow``）。
        writes_spell_icon: 更新图标时是否同时写 ``official_db.spell_icon_name``。
    """

    type: str
    plural: str
    label: str
    schema_cls: builtins.type[Any]
    orm_cls: builtins.type[Any]
    checks_duplicate_ids: bool = False
    supports_patch: bool = False
    supports_patch_preview: bool = False
    releasable: bool = False
    supports_flow: bool = False
    writes_spell_icon: bool = True

    @property
    def sqlite_extra_columns(self) -> tuple[str, ...]:
        """该类型 ORM 表上除公共列外的列名（按表定义顺序）。"""
        columns = self.orm_cls.__table__.columns
        return tuple(column.name for column in columns if column.name not in _BASE_COLUMNS)


RESOURCE_SPECS: tuple[ResourceSpec, ...] = (
    ResourceSpec(
        type="mount",
        plural="mounts",
        label="坐骑",
        schema_cls=MountSchema,
        orm_cls=Mount,
        checks_duplicate_ids=True,
        supports_patch=True,
        supports_patch_preview=True,
        releasable=True,
        supports_flow=True,
    ),
    ResourceSpec(
        type="pet",
        plural="pets",
        label="小宠物",
        schema_cls=PetSchema,
        orm_cls=Pet,
        supports_patch=True,
        supports_patch_preview=True,
    ),
    ResourceSpec(
        type="npc",
        plural="npcs",
        label="NPC",
        schema_cls=NpcSchema,
        orm_cls=Npc,
    ),
    ResourceSpec(
        type="costume",
        plural="costumes",
        label="变装",
        schema_cls=CostumeSchema,
        orm_cls=Costume,
        checks_duplicate_ids=True,
        supports_patch=True,
        supports_patch_preview=True,
        releasable=True,
        supports_flow=True,
    ),
    ResourceSpec(
        type="item",
        plural="items",
        label="物品",
        schema_cls=ItemSchema,
        orm_cls=Item,
        checks_duplicate_ids=True,
        supports_patch_preview=True,
        supports_flow=True,
        writes_spell_icon=False,
    ),
)

RESOURCE_SPEC_BY_TYPE: dict[str, ResourceSpec] = {spec.type: spec for spec in RESOURCE_SPECS}
RESOURCE_SPEC_BY_PLURAL: dict[str, ResourceSpec] = {spec.plural: spec for spec in RESOURCE_SPECS}
ALL_RESOURCE_TYPES: tuple[str, ...] = tuple(spec.type for spec in RESOURCE_SPECS)
TYPE_TO_DIR: dict[str, str] = {spec.type: spec.plural for spec in RESOURCE_SPECS}
RESOURCE_TYPE_MAP: dict[str, tuple[Any, type]] = {
    spec.plural: (spec.orm_cls, spec.schema_cls) for spec in RESOURCE_SPECS
}
SQLITE_TYPE_EXTRA_COLUMNS: tuple[str, ...] = tuple(
    dict.fromkeys(col for spec in RESOURCE_SPECS for col in spec.sqlite_extra_columns)
)


def types_where(predicate_name: str) -> tuple[str, ...]:
    """按能力位筛选资源类型（保持注册表顺序）。"""
    return tuple(spec.type for spec in RESOURCE_SPECS if getattr(spec, predicate_name))


def get_spec(resource_type: str) -> ResourceSpec | None:
    """按类型代码取注册项；未知类型返回 None。"""
    return RESOURCE_SPEC_BY_TYPE.get(resource_type)


def plural_dir(resource_type: str) -> str:
    """类型 → 目录名；未知类型显式报错，不隐式拼复数。"""
    spec = RESOURCE_SPEC_BY_TYPE.get(resource_type)
    if spec is None:
        raise ValueError(f"未知资源类型：{resource_type}")
    return spec.plural
