"""MD20 v264 头部与动画表的可修复视图。"""

from __future__ import annotations

import struct
from pathlib import Path

from .. import layout as L
from .constants import (
    ANIM_TABLE_OFFSET,
    GROUP_COUNT,
    GROUP_FLAG_BIT,
    GROUP_HEADER_OFFSET,
    LOOKUP_TABLE_OFFSET,
    TEX_GROUP_OFFSET,
)


class RepairStandError(RuntimeError):
    """站立动画提升失败（记录 animID 不符或记录被查找表引用）。"""


class M2File:
    """MD20 v264 头部与动画表。"""

    def __init__(self, path: Path, root: Path) -> None:
        self.path = path
        self.root = root
        self.data = path.read_bytes()
        self.global_flags = L.u32(self.data, L.Header.GLOBAL_FLAGS)
        self.anim_count = L.u32(self.data, L.Header.ANIMATIONS)
        self.anim_offset = L.u32(self.data, ANIM_TABLE_OFFSET)
        self.lookup_count = L.u32(self.data, L.Header.ANIM_LOOKUP)
        self.lookup_offset = L.u32(self.data, LOOKUP_TABLE_OFFSET)
        self.tex_group_offset = L.u32(self.data, TEX_GROUP_OFFSET)

    @property
    def key(self) -> str:
        """相对扫描根目录的 posix 路径，用于报告与备份子路径。"""
        return self.path.relative_to(self.root).as_posix()

    def anim_id(self, index: int) -> int:
        """读取记录 index 的 animID（u32）。"""
        return L.u32(self.data, self.anim_offset + index * L.STRIDE_ANIM)

    def set_anim_id(self, index: int, value: int) -> None:
        """改写记录 index 的 animID。"""
        base = self.anim_offset + index * L.STRIDE_ANIM
        self.data = self.data[:base] + struct.pack("<I", value) + self.data[base + 4 :]

    def record_bytes(self, index: int) -> bytes:
        """取记录 index 的原始 64 字节。"""
        base = self.anim_offset + index * L.STRIDE_ANIM
        return self.data[base : base + L.STRIDE_ANIM]

    def set_anim_offset(self, offset: int) -> None:
        """改写 0x20 动画表 offset 字段。"""
        self.data = (
            self.data[:ANIM_TABLE_OFFSET]
            + struct.pack("<I", offset)
            + self.data[ANIM_TABLE_OFFSET + 4 :]
        )
        self.anim_offset = offset

    def lookup(self) -> list[int]:
        """读取动画查找表（记录下标 u16 数组）。"""
        return [L.u16(self.data, self.lookup_offset + i * 2) for i in range(self.lookup_count)]

    def set_lookup(self, slot: int, record_index: int) -> None:
        """改写查找表 slot 指向的记录下标。"""
        offset = self.lookup_offset + slot * 2
        self.data = self.data[:offset] + struct.pack("<H", record_index) + self.data[offset + 2 :]

    def group_header(self) -> tuple[int, int]:
        """读取 0x130 组头 (count, offset)。"""
        return (
            L.u32(self.data, GROUP_HEADER_OFFSET),
            L.u32(self.data, GROUP_HEADER_OFFSET + 4),
        )

    def set_group_header(self, count: int, offset: int) -> None:
        """改写 0x130 组头为 (count, offset)。"""
        base = GROUP_HEADER_OFFSET
        self.data = self.data[:base] + struct.pack("<II", count, offset) + self.data[base + 8 :]

    def expected_group(self) -> tuple[int, int]:
        """组头应有的值：count=2，数组紧挨在 0x88 组数组前面。"""
        return GROUP_COUNT, self.tex_group_offset - 2 * GROUP_COUNT

    def group_array(self) -> tuple[int, int]:
        """读取 0x88 组数组前紧邻的 u16 对（规范值 [1, 4]）。"""
        offset = self.tex_group_offset - 2 * GROUP_COUNT
        return L.u16(self.data, offset), L.u16(self.data, offset + 2)

    def find_anim(self, target: int) -> int | None:
        """模拟客户端 0x832c48 的查找；找不到返回 None（客户端返回 0xFFFF）。"""
        if not self.lookup_count:
            # nLut==0 时客户端退回线性扫描 0x832c10
            for index in range(self.anim_count):
                if L.u16(self.data, self.anim_offset + index * L.STRIDE_ANIM) == target:
                    return index
            return None
        slot = target % self.lookup_count
        k = 0
        while True:
            index = L.u16(self.data, self.lookup_offset + slot * 2)
            if index == L.NONE:
                return None
            if L.u16(self.data, self.anim_offset + index * L.STRIDE_ANIM) == target:
                return index
            k += 1
            slot = (slot + k * k) % self.lookup_count

    def is_damaged_group(self) -> bool:
        """组头被旧工具改写（记录 0 与组头重叠的文件）。"""
        if not self.global_flags & GROUP_FLAG_BIT:
            return False  # bit3 没开，客户端根本不解析 0x130 组
        if self.anim_offset != GROUP_HEADER_OFFSET:
            return False  # 组头是正常头字段，没被动过
        return self.group_header() != self.expected_group()

    def rebuild_table_with_stand(self, stand_from: int) -> None:
        """把动画表挪到文件尾，记录 0 换成站立动画。

        动画表起点在 0x130 时，0x130 组头与记录 0 是同一 8 字节，组头的 count
        就是记录 0 的 animID、offset 就是记录 0 的 anim ofs，两者没法分开。
        要让记录 0 成为站立动画，只能把动画表整体挪走，0x130 组头才独立成
        字段（语料里 743 个文件就是这种布局）。

        查找表存的是记录下标而非偏移，记录顺序保持不变就不用动查找表。
        原来占用记录 0 的那条是组头载体（animID=2、offset 指向组数组，不是真
        动画），重建后被站立动画取代。
        """
        records = [self.record_bytes(i) for i in range(self.anim_count)]
        stand = bytearray(records[stand_from])
        struct.pack_into("<I", stand, 0, 0)  # animID = 0
        table = bytes(stand) + b"".join(records[1:])
        self.data += b"\0" * (-len(self.data) % 16) + table
        self.set_anim_offset(len(self.data) - len(table))
        self.set_group_header(*self.expected_group())

    def has_stand(self) -> bool:
        """客户端动画查找能否命中 animID=0（站立动画）。"""
        return self.find_anim(0) is not None
