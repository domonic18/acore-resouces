"""资源类型注册表（app.models.resource_registry）与各域派生常量的一致性测试。

各域不应再各写一份类型清单：本测试锁定注册表派生结果与既有对外契约（预览
Literal、权限码、补丁能力集、SQLite 扩展列）一致，防止漂移。
"""

from __future__ import annotations

from typing import get_args

import pytest

from app.api.preview import RESOURCE_TYPES as PREVIEW_API_TYPES
from app.auth.permissions import PERMISSION_CODES, RESOURCE_PERM_CODES
from app.models.resource_registry import (
    ALL_RESOURCE_TYPES,
    RESOURCE_SPEC_BY_PLURAL,
    RESOURCE_SPEC_BY_TYPE,
    RESOURCE_SPECS,
    RESOURCE_TYPE_MAP,
    SQLITE_TYPE_EXTRA_COLUMNS,
    TYPE_TO_DIR,
    get_spec,
    plural_dir,
    types_where,
)
from app.patches.constants import SQL_TYPE_LABELS
from app.patches.exporter.templates import (
    PREVIEW_RESOURCE_TYPES,
    SUPPORTED_PATCH_RESOURCE_TYPES,
)
from app.patches.lineup import RELEASE_RESOURCE_TYPES
from app.resources.store import SQLITE_EXTRA_COLUMNS
from app.resources.validation import ID_CHECKED_RESOURCE_TYPES
from app.schemas.preview import PreviewResourceType


def test_specs_are_unique_and_indexed() -> None:
    """类型代码与目录名各自唯一；各索引与注册表一致。"""
    assert len({spec.type for spec in RESOURCE_SPECS}) == len(RESOURCE_SPECS)
    assert len({spec.plural for spec in RESOURCE_SPECS}) == len(RESOURCE_SPECS)
    assert set(RESOURCE_SPEC_BY_TYPE) == set(ALL_RESOURCE_TYPES)
    assert set(RESOURCE_SPEC_BY_PLURAL) == {spec.plural for spec in RESOURCE_SPECS}
    expected_dir_map = {spec.type: spec.plural for spec in RESOURCE_SPECS}
    assert expected_dir_map == TYPE_TO_DIR
    expected_type_map = {spec.plural: (spec.orm_cls, spec.schema_cls) for spec in RESOURCE_SPECS}
    assert expected_type_map == RESOURCE_TYPE_MAP
    for spec in RESOURCE_SPECS:
        assert spec.orm_cls.__tablename__ == spec.plural
        assert get_spec(spec.type) is spec
        assert plural_dir(spec.type) == spec.plural


def test_unknown_type_rejected() -> None:
    """未知类型：get_spec 返回 None，plural_dir 显式报错不隐式拼复数。"""
    assert get_spec("achievement") is None
    with pytest.raises(ValueError, match="achievement"):
        plural_dir("achievement")


def test_sqlite_extra_columns_match_orm_tables() -> None:
    """扩展列由各 ORM 表列减公共列派生，store 合并 tags 后与派生一致。"""
    for spec in RESOURCE_SPECS:
        table_columns = set(spec.orm_cls.__table__.columns.keys())
        assert set(spec.sqlite_extra_columns) == table_columns - {
            "id",
            "model_folder",
            "preview_image",
            "debug_status",
            "added_status",
            "tags",
            "raw_yaml",
        }
    expected_columns = ("tags", *SQLITE_TYPE_EXTRA_COLUMNS)
    assert expected_columns == SQLITE_EXTRA_COLUMNS
    assert len(SQLITE_TYPE_EXTRA_COLUMNS) == len(set(SQLITE_TYPE_EXTRA_COLUMNS))


def test_capability_derived_domains() -> None:
    """权限码、预览、补丁、发布、重复 ID 能力集均由注册表派生。"""
    assert ALL_RESOURCE_TYPES == ("mount", "pet", "npc", "costume", "item")
    assert get_args(PreviewResourceType) == ALL_RESOURCE_TYPES
    assert PREVIEW_API_TYPES == ALL_RESOURCE_TYPES
    expected_permissions = ("dist", *ALL_RESOURCE_TYPES)
    assert expected_permissions == PERMISSION_CODES
    assert RESOURCE_PERM_CODES == ALL_RESOURCE_TYPES
    assert (
        SUPPORTED_PATCH_RESOURCE_TYPES
        == types_where("supports_patch")
        == (
            "mount",
            "pet",
            "costume",
        )
    )
    assert (
        PREVIEW_RESOURCE_TYPES
        == types_where("supports_patch_preview")
        == (
            "mount",
            "pet",
            "costume",
            "item",
        )
    )
    assert RELEASE_RESOURCE_TYPES == types_where("releasable") == ("mount", "costume")
    assert frozenset(types_where("checks_duplicate_ids")) == ID_CHECKED_RESOURCE_TYPES
    expected_checked = frozenset({"mount", "costume", "item"})
    assert expected_checked == ID_CHECKED_RESOURCE_TYPES
    assert set(types_where("supports_flow")) == {"mount", "costume", "item"}
    expected_labels = {spec.type: spec.label for spec in RESOURCE_SPECS}
    assert expected_labels == SQL_TYPE_LABELS
    assert {spec.type for spec in RESOURCE_SPECS if not spec.writes_spell_icon} == {"item"}
