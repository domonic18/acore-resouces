"""原生形态（CreatureDisplayInfo）模型资源解析。

变装原生款在 YAML 里只有 ``costume.display_id``（没有 model_folder）。这里在
预览层用本地 ``data/wow-dbc/`` 的 CreatureDisplayInfo / CreatureModelData 反查
形态对应的模型，并把模型文件约定在工作区的 ``sources/costumes/native-{display_id}/``。
不依赖 app.dbc（预览域保持叶子地位），直接用 wow_dbc_tool 只读 DBC。
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.preview.texture_variations import TEXTURE_VARIATION_DBC_FIELDS
from wow_dbc_tool import DBCFile
from wow_dbc_tool.schema.registry import SchemaRegistry

NATIVE_DISPLAY_FOLDER_PREFIX = "native-"
CREATURE_DISPLAY_DBC = "CreatureDisplayInfo.dbc"
CREATURE_MODEL_DBC = "CreatureModelData.dbc"

# DBC 记录缓存上限（CDI 约 2.4 万行），按 (path, mtime, size) 失效。
_DBC_CACHE_LIMIT = 8
_dbc_cache: OrderedDict[tuple[str, int, int], dict[int, dict[str, Any]]] = OrderedDict()


@dataclass(frozen=True)
class NativeDisplayInfo:
    """一个原生 CreatureDisplayInfo 的预览目标解析结果。"""

    display_id: int
    model_id: int | None
    model_name: str | None
    texture_variations: tuple[str, str, str]
    model_folder: str
    resource_dir: Path
    extended_display_info_id: int | None = None


def _ensure_schema(dbc_file: str) -> None:
    """确保 wow-dbc-tool 已加载该表的字段 schema（预览域不 import app.dbc）。"""
    if SchemaRegistry.get(dbc_file):
        return
    table = dbc_file.removesuffix(".dbc")
    schema_path = (
        settings.project_root / "tools" / "wow-dbc-tool" / "schemas" / f"{table}.schema.json"
    )
    if schema_path.is_file():
        SchemaRegistry.load_from_file(schema_path)


def _load_records(dbc_file: str) -> dict[int, dict[str, Any]]:
    """读取 DBC 全部记录并按 ID 建索引；文件缺失或无法解析时返回空字典。"""
    path = settings.wow_dbc_dir / dbc_file
    if not path.is_file():
        return {}
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    cached = _dbc_cache.get(key)
    if cached is not None:
        _dbc_cache.move_to_end(key)
        return cached

    try:
        _ensure_schema(dbc_file)
        dbc = DBCFile(path)
        dbc.load()
    except Exception:  # 损坏的本地 DBC 不应让预览接口 500
        return {}

    records: dict[int, dict[str, Any]] = {}
    for record in dbc.records:
        data = record.to_dict()
        record_id = data.get("ID")
        if record_id is None:
            continue
        try:
            records[int(record_id)] = data
        except (TypeError, ValueError):
            continue

    _dbc_cache[key] = records
    while len(_dbc_cache) > _DBC_CACHE_LIMIT:
        _dbc_cache.popitem(last=False)
    return records


def _normalize_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _variation_slots(record: dict[str, Any]) -> tuple[str, str, str]:
    slots = [str(record.get(field) or "").strip() for field in TEXTURE_VARIATION_DBC_FIELDS]
    return (slots[0], slots[1], slots[2])


def resolve_native_display(display_id: int) -> NativeDisplayInfo | None:
    """把 CreatureDisplayInfo.ID 解析为预览目标。

    Args:
        display_id: 形态的 CreatureDisplayInfo ID（YAML ``costume.display_id``）。

    Returns:
        解析结果；DBC 缺失或找不到该形态时返回 None。
    """
    cdi = _load_records(CREATURE_DISPLAY_DBC).get(display_id)
    if cdi is None:
        return None
    model_id = _normalize_int(cdi.get("ModelID"))
    model_name: str | None = None
    if model_id is not None:
        cmd = _load_records(CREATURE_MODEL_DBC).get(model_id)
        if cmd is not None:
            raw_name = cmd.get("ModelName")
            if isinstance(raw_name, str) and raw_name.strip():
                model_name = raw_name.strip()
    model_folder = f"{NATIVE_DISPLAY_FOLDER_PREFIX}{display_id}"
    return NativeDisplayInfo(
        display_id=display_id,
        model_id=model_id,
        model_name=model_name,
        texture_variations=_variation_slots(cdi),
        model_folder=model_folder,
        resource_dir=settings.sources_dir / "costumes" / model_folder,
        extended_display_info_id=_normalize_int(cdi.get("ExtendedDisplayInfoID")),
    )
