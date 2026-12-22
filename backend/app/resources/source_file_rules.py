"""sources 目录条目的目标类型规则与 YAML 改写计划（纯函数，不落盘）。

规则只看目标本身：顶层 / icons / 原生 display 目录 / 资源模型目录内外；与新名字有关的
规则（大小写 / 扩展名 / 词干锁定）在计划阶段判定。计划项持有深拷贝的资源副本与修改动作，
由 ``source_files`` 服务逐项落盘。
"""

from __future__ import annotations

import struct
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path, PurePosixPath

from app.preview.m2_reader import read_m2_metadata
from app.preview.native_display import NATIVE_DISPLAY_FOLDER_PREFIX
from app.resources.source_file_errors import SourceFileConflictError
from app.resources.source_refs import SourceRef, SourceRefIndex, fold_path
from app.schemas.resource import Resource

# M2 关联文件：按词干与 .m2 配对（skin / 物理 / 外置动画），改名只允许改大小写
COMPANION_SUFFIXES = frozenset({".skin", ".phys", ".anim", ".bone"})
# 资源模型目录固定两层：{类型目录}/{model_folder}；原生 display 目录按同层识别
RESOURCE_DIR_DEPTH = 2
STEM_LOCKED_MESSAGE = "模型文件与 M2 关联文件按词干配对，只允许改大小写"
TOP_LEVEL_REASON = "顶层目录 / 文件是资源分类根，不在此处操作"
ICONS_REASON = "图标库由 icon_index 维护，不在此处操作"


@dataclass(frozen=True)
class Rules:
    """目标的重命名 / 删除允许态与被禁原因。"""

    rename_allowed: bool
    rename_block_reason: str | None
    delete_allowed: bool
    delete_block_reason: str | None


def blocked(reason: str) -> Rules:
    """两条操作都禁止，共用同一原因。"""
    return Rules(False, reason, False, reason)


def allowed() -> Rules:
    """两条操作都允许。"""
    return Rules(True, None, True, None)


def is_native_dir(parts: tuple[str, ...]) -> bool:
    """是否为变装原生 display 资产目录（costumes/native-{displayId}）。"""
    return (
        len(parts) == RESOURCE_DIR_DEPTH
        and parts[0] == "costumes"
        and parts[1].startswith(NATIVE_DISPLAY_FOLDER_PREFIX)
    )


def dir_rules(index: SourceRefIndex, rel: str, parts: tuple[str, ...]) -> Rules:
    """目录规则：原生 display 目录只许删；资源模型目录两条都许；其内部与上级都禁。"""
    if is_native_dir(parts):
        return Rules(
            False, "原生 display 目录名由 display id 派生，重命名会破坏预览解析", True, None
        )
    if index.folder_refs(rel):
        return allowed()
    if index.has_folder_above(rel):
        return blocked("目录位于资源模型目录内部，模型 / 贴图按相对路径引用")
    if index.has_folder_at_or_under(rel):
        return blocked("目录内含资源模型目录，请逐个操作具体模型目录")
    return allowed()


def rules_for(index: SourceRefIndex, rel: str, target: Path) -> Rules:
    """目标类型规则：只看目标本身；与新名字有关的规则（大小写 / 扩展名）在改名时判。"""
    parts = PurePosixPath(rel).parts
    if len(parts) == 1:
        return blocked(TOP_LEVEL_REASON)
    if parts[0] == "icons":
        return blocked(ICONS_REASON)
    if target.is_dir():
        return dir_rules(index, rel, parts)
    return allowed()


@dataclass
class PlannedUpdate:
    """一条待落盘的 YAML 改写：深拷贝的资源副本 + 对副本的修改动作。"""

    ref: SourceRef
    resource: Resource
    apply: Callable[[], None]


def _set_model_folder(resource: Resource, new_name: str) -> None:
    resource.model_folder = new_name


def _set_model_name_tail(resource: Resource, new_name: str) -> None:
    old = resource.dbc.creature_model_data.model_name or ""
    head, sep, _ = old.rpartition("\\")
    resource.dbc.creature_model_data.model_name = f"{head}{sep}{new_name}"


def _set_texture_variation(resource: Resource, field_name: str, new_stem: str) -> None:
    setattr(resource.dbc.creature_display_info, field_name, new_stem)


def plan_folder_updates(index: SourceRefIndex, rel: str, new_name: str) -> list[PlannedUpdate]:
    """目录改名：每个引用资源的 model_folder 改为新目录名。"""
    planned: list[PlannedUpdate] = []
    for ref in index.folder_refs(rel):
        resource = ref.resource.model_copy(deep=True)
        action = partial(_set_model_folder, resource, new_name)
        planned.append(PlannedUpdate(ref, resource, action))
    return planned


def plan_model_updates(index: SourceRefIndex, rel: str, new_name: str) -> list[PlannedUpdate]:
    """.m2 大小写改名：同步 creature_model_data.model_name 的文件名段。"""
    planned: list[PlannedUpdate] = []
    for ref in index.file_refs(rel):
        if ref.kind == "model_name":
            resource = ref.resource.model_copy(deep=True)
            action = partial(_set_model_name_tail, resource, new_name)
            planned.append(PlannedUpdate(ref, resource, action))
    return planned


def _embedded_in_sibling_m2(directory: Path, blp_name: str) -> bool | None:
    """同目录 M2 贴图表是否内嵌引用该贴图（按文件名忽略大小写比较）；M2 解析失败返回 None。"""
    wanted = fold_path(blp_name)
    for m2_path in sorted(directory.glob("*.m2")):
        try:
            metadata = read_m2_metadata(m2_path)
        except (OSError, ValueError, struct.error):
            return None
        for texture in metadata.textures:
            if fold_path(texture.filename.replace("\\", "/").rsplit("/", 1)[-1]) == wanted:
                return True
    return False


def _check_texture_stem_unlocked(refs: list[SourceRef], target: Path, case_only: bool) -> None:
    if case_only:
        return
    if not refs:
        raise SourceFileConflictError(
            "stem_locked", "该贴图未被贴图替换槽引用，改名会断开 M2 内嵌贴图"
        )
    embedded = _embedded_in_sibling_m2(target.parent, target.name)
    if embedded is None:
        raise SourceFileConflictError("stem_locked", "同目录 M2 无法解析，不能确认贴图未被内嵌引用")
    if embedded:
        raise SourceFileConflictError(
            "stem_locked", "该贴图同时被同目录 M2 内嵌引用，改名会导致模型白模"
        )


def plan_texture_updates(
    index: SourceRefIndex, rel: str, target: Path, new_name: str, case_only: bool
) -> list[PlannedUpdate]:
    """.blp 改名：命中贴图替换槽的引用改为新词干；词干变化须先通过内嵌引用检查。"""
    refs = [ref for ref in index.file_refs(rel) if ref.kind == "texture_variation"]
    _check_texture_stem_unlocked(refs, target, case_only)
    new_stem = PurePosixPath(new_name).stem
    planned: list[PlannedUpdate] = []
    for ref in refs:
        resource = ref.resource.model_copy(deep=True)
        field_name = ref.field_name or "texture_variation_1"
        action = partial(_set_texture_variation, resource, field_name, new_stem)
        planned.append(PlannedUpdate(ref, resource, action))
    return planned


def plan_updates(
    index: SourceRefIndex, rel: str, target: Path, new_name: str, case_only: bool
) -> list[PlannedUpdate]:
    """按目标类型分派 YAML 改写计划；不允许的改名在此抛 Conflict（stem_locked）。"""
    if target.is_dir():
        return plan_folder_updates(index, rel, new_name)
    suffix = target.suffix.lower()
    if suffix == ".m2":
        if not case_only:
            raise SourceFileConflictError("stem_locked", STEM_LOCKED_MESSAGE)
        return plan_model_updates(index, rel, new_name)
    if suffix == ".blp":
        return plan_texture_updates(index, rel, target, new_name, case_only)
    if suffix in COMPANION_SUFFIXES and not case_only:
        raise SourceFileConflictError("stem_locked", STEM_LOCKED_MESSAGE)
    return []
