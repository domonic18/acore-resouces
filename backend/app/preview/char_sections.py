"""玩家种族外观的 DBC 链解析（CreatureDisplayInfoExtra / CharSections）。

玩家种族模型的真实贴图由 CreatureDisplayInfoExtra（种族 / 性别 / 肤色 / 脸型 /
发型 / 发色 / 胡须）→ CharSections 决定。本模块只读解析这两张 DBC（wow-dbc-tool 的
schema 不覆盖 CharSections，CreatureDisplayInfoExtra 只有空 schema），把形态的
CreatureDisplayInfoExtra ID 解析成每个贴图类型的合成配方；布局见
:mod:`app.preview.char_layout`。
"""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, TypeVar, cast

from app.core.config import settings
from app.preview.char_layout import (
    SLOT_TYPES,
    CharacterAppearance,
    SectionTable,
    TextureSlot,
    build_slot,
)

CHAR_SECTIONS_DBC = "CharSections.dbc"
CREATURE_DISPLAY_INFO_EXTRA_DBC = "CreatureDisplayInfoExtra.dbc"

# CharSections 记录：ID, Race, Sex, Section, Texture1..3, Flags, Variation, Color
_CHAR_SECTIONS_FIELDS = 10
# CreatureDisplayInfoExtra 记录：ID, Race, Sex, Skin, Face, HairStyle, HairColor, FacialHair, …
_EXTRA_FIELDS = 8

T = TypeVar("T")
_table_cache: dict[str, tuple[tuple[int, int], Any]] = {}


def _read_wdbc(path: Path) -> tuple[list[tuple[int, ...]], bytes]:
    data = path.read_bytes()
    magic, count, field_count, record_size, _ = struct.unpack_from("<4s4I", data, 0)
    if magic != b"WDBC" or field_count == 0 or record_size != field_count * 4:
        raise ValueError(f"不是支持的 WDBC 表：{path}")
    records = [
        struct.unpack_from(f"<{field_count}i", data, 20 + i * record_size) for i in range(count)
    ]
    return records, data[20 + count * record_size :]


def _string_at(block: bytes, offset: int) -> str:
    if offset <= 0 or offset >= len(block):
        return ""
    end = block.find(b"\x00", offset)
    return block[offset : end if end >= 0 else len(block)].decode("utf-8", "replace")


def _load_table(dbc_file: str, build: Callable[[list[tuple[int, ...]], bytes], T]) -> T | None:
    """读取并按 (mtime, size) 缓存一张 DBC 的派生索引；文件缺失或损坏返回 None。"""
    path = settings.wow_dbc_dir / dbc_file
    if not path.is_file():
        return None
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _table_cache.get(dbc_file)
    if cached is not None and cached[0] == key:
        return cast(T, cached[1])
    try:
        records, string_block = _read_wdbc(path)
        result = build(records, string_block)
    except (OSError, ValueError, struct.error):
        return None
    _table_cache[dbc_file] = (key, result)
    return result


def load_display_appearances() -> dict[int, CharacterAppearance] | None:
    """CreatureDisplayInfoExtra 全表索引（ID → 外观选择）。"""
    return _load_table(
        CREATURE_DISPLAY_INFO_EXTRA_DBC,
        lambda records, _: {
            r[0]: CharacterAppearance(r[1], r[2], r[3], r[4], r[5], r[6], r[7])
            for r in records
            if len(r) >= _EXTRA_FIELDS
        },
    )


def load_char_sections() -> SectionTable | None:
    """CharSections 全表索引：(Race, Sex, Section, Variation, Color) → (Texture1, 2, 3)。"""
    return _load_table(
        CHAR_SECTIONS_DBC,
        lambda records, block: {
            (r[1], r[2], r[3], r[8], r[9]): (
                _string_at(block, r[4]),
                _string_at(block, r[5]),
                _string_at(block, r[6]),
            )
            for r in records
            if len(r) == _CHAR_SECTIONS_FIELDS
        },
    )


def resolve_char_texture_slots(
    extended_display_info_id: int, resource_dir: Path, texture_types: Iterable[int]
) -> list[TextureSlot]:
    """把玩家种族模型的贴图类型槽解析成合成配方。

    Args:
        extended_display_info_id: 形态的 CreatureDisplayInfoExtra ID
            （CreatureDisplayInfo.ExtendedDisplayInfoID，0 表示无外观）。
        resource_dir: 模型资源目录（层文件按客户端目录结构放在其下）。
        texture_types: 模型 M2 贴表格实际用到的贴图类型。

    Returns:
        按类型升序的配方；非玩家种族形态、DBC 缺失或基础层文件缺失时为空列表。
    """
    wanted = sorted(SLOT_TYPES.intersection(texture_types))
    if not wanted or extended_display_info_id <= 0:
        return []
    appearances = load_display_appearances()
    sections = load_char_sections()
    if appearances is None or sections is None:
        return []
    appearance = appearances.get(extended_display_info_id)
    if appearance is None:
        return []
    slots: list[TextureSlot] = []
    for texture_type in wanted:
        try:
            slot = build_slot(texture_type, appearance, sections, resource_dir)
        except FileNotFoundError:
            continue
        if slot is not None:
            slots.append(slot)
    return slots
