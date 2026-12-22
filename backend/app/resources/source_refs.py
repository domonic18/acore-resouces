"""sources 目录 → 资源 YAML 引用的反向索引。

资源目录页的删除 / 重命名要先知道目标被哪些 YAML 以什么方式引用。索引单次遍历
``list_resources()`` 建成，键是 NFC 归一 + casefold 的 sources 相对路径：macOS 文件
系统大小写不敏感，磁盘上的 NFD 文件名也要能和 YAML 里的写法对上。
"""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal

from app.preview.asset_resolver import RESOURCE_TYPE_TO_SOURCE_DIR
from app.preview.native_display import NATIVE_DISPLAY_FOLDER_PREFIX
from app.preview.texture_variations import TEXTURE_VARIATION_FIELDS
from app.resources.store import list_resources
from app.schemas.files import FileRefOut
from app.schemas.resource import Costume, Resource

RefKind = Literal["model_folder", "model_name", "texture_variation", "icon"]

# CreatureModelData.ModelName 的客户端路径前缀；其后是相对模型目录的路径
_MODEL_NAME_PREFIX = "creature\\"
# 图标 .blp 所在目录（与 preview.icon_index.icon_base_dir 同口径）
_ICONS_REL = "icons/interface/icons"
_ICON_FIELDS = ("icon_name", "spell_icon_name")


def fold_path(rel: str) -> str:
    """索引键：NFC 归一 + casefold，NFD 磁盘名与大小写差异都归到同一键。"""
    return unicodedata.normalize("NFC", rel).casefold()


@dataclass(frozen=True)
class SourceRef:
    """一条资源引用：哪个资源、以哪种方式、经哪个 YAML 字段。"""

    resource: Resource
    kind: RefKind
    field_name: str | None = None

    def out(self) -> FileRefOut:
        """转 API 契约。"""
        return FileRefOut(
            resource_type=self.resource.resource_type,
            resource_id=self.resource.id,
            resource_name=self.resource.official_db.name,
            kind=self.kind,
            field=self.field_name,
        )


def _dedupe(refs: list[SourceRef]) -> list[SourceRef]:
    """同一资源同一引用方式只留一条（两个图标字段指向同一文件时去重），按资源排序。"""
    seen: set[tuple[str, int, str]] = set()
    unique: list[SourceRef] = []
    for ref in refs:
        key = (ref.resource.resource_type, ref.resource.id, ref.kind)
        if key in seen:
            continue
        seen.add(key)
        unique.append(ref)
    unique.sort(key=lambda r: (r.resource.resource_type, r.resource.id))
    return unique


@dataclass
class SourceRefIndex:
    """sources 相对路径（fold 后）→ 引用列表；folders 是目录引用，files 是文件引用。"""

    folders: dict[str, list[SourceRef]] = field(default_factory=lambda: defaultdict(list))
    files: dict[str, list[SourceRef]] = field(default_factory=lambda: defaultdict(list))

    def add_folder(self, rel: str, ref: SourceRef) -> None:
        """登记目录引用。"""
        self.folders[fold_path(rel)].append(ref)

    def add_file(self, rel: str, ref: SourceRef) -> None:
        """登记文件引用。"""
        self.files[fold_path(rel)].append(ref)

    def folder_refs(self, rel: str) -> list[SourceRef]:
        """把 ``rel`` 当作资源模型目录的引用（精确匹配）。"""
        return list(self.folders.get(fold_path(rel), []))

    def file_refs(self, rel: str) -> list[SourceRef]:
        """指向 ``rel`` 文件的引用（精确匹配）。"""
        return list(self.files.get(fold_path(rel), []))

    def has_folder_at_or_under(self, rel: str) -> bool:
        """目标路径本身或其下任意层级是否存在资源目录。"""
        key = fold_path(rel)
        return any(k == key or k.startswith(key + "/") for k in self.folders)

    def has_folder_above(self, rel: str) -> bool:
        """目标路径是否位于某个资源目录内部。"""
        key = fold_path(rel)
        return any(key.startswith(k + "/") for k in self.folders)

    def inside(self, rel: str) -> list[SourceRef]:
        """等于 rel 或位于其下任意层级的全部引用（去重排序）。"""
        key = fold_path(rel)
        prefix = key + "/"
        found = [
            ref
            for table in (self.folders, self.files)
            for k, refs in table.items()
            if k == key or k.startswith(prefix)
            for ref in refs
        ]
        return _dedupe(found)


def _resource_folder_rel(resource: Resource) -> str | None:
    """资源模型目录的 sources 相对路径；无法定位（非变装且无 model_folder）返回 None。

    变装原生 display 款没有 model_folder，预览按 ``costumes/native-{display_id}`` 约定
    目录解析，这里按同一约定登记。
    """
    asset_root = getattr(resource, "asset_root", None)
    subdir = asset_root or RESOURCE_TYPE_TO_SOURCE_DIR.get(
        resource.resource_type, f"{resource.resource_type}s"
    )
    if resource.model_folder:
        return f"{subdir}/{resource.model_folder}"
    if isinstance(resource, Costume):
        return f"costumes/{NATIVE_DISPLAY_FOLDER_PREFIX}{resource.costume.display_id}"
    return None


def index_source_refs() -> SourceRefIndex:
    """遍历全部资源建立引用索引（资源读取走进程内缓存，外部 YAML 改动自动感知）。"""
    index = SourceRefIndex()
    for resource in list_resources():
        folder_rel = _resource_folder_rel(resource)
        if folder_rel is None:
            continue
        folder_field = "costume.display_id" if not resource.model_folder else "model_folder"
        index.add_folder(folder_rel, SourceRef(resource, "model_folder", folder_field))
        for field_name in TEXTURE_VARIATION_FIELDS:
            stem = getattr(resource.dbc.creature_display_info, field_name)
            if stem:
                index.add_file(
                    f"{folder_rel}/{stem}.blp", SourceRef(resource, "texture_variation", field_name)
                )
        model_name = resource.dbc.creature_model_data.model_name
        if model_name and model_name.lower().startswith(_MODEL_NAME_PREFIX):
            index.add_file(
                f"{folder_rel}/{model_name[len(_MODEL_NAME_PREFIX) :]}",
                SourceRef(resource, "model_name", "model_name"),
            )
        for field_name in _ICON_FIELDS:
            icon = getattr(resource.official_db, field_name)
            if icon:
                index.add_file(f"{_ICONS_REL}/{icon}.blp", SourceRef(resource, "icon", field_name))
    return index
