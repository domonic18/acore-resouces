"""外部 .anim 轨道偏移越界检查：发进补丁会让客户端读越界崩溃。"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from m2conv import layout as m2_layout

# 外部 .anim 文件格式魔数
ANIM_FILE_MAGIC = b"AFM2"
ANIM_MODERN_MAGIC = b"MAOF"
ANIM_FILE_HEADER_SIZE = 8
MAX_TRACK_ENTRY_COUNT = 100_000

# 骨骼轨道 → 单键值字节数（时间戳固定 u32×count）
BONE_TRACK_VALUE_SIZES: dict[int, int] = {
    m2_layout.BONE_TRACK_TRANSLATION: 12,
    m2_layout.BONE_TRACK_ROTATION: 8,
    m2_layout.BONE_TRACK_SCALE: 12,
}


@dataclass(frozen=True)
class SequenceBounds:
    """一条外部序列对目标 .anim 做越界检查的上下文。"""

    data: bytes
    seq_index: int
    base: int
    anim_size: int

    def track_out_of_range(self, count_in_table: int, table_offset: int, element_size: int) -> bool:
        """判断某条轨道在外部 .anim 里的键块是否越过文件末尾。"""
        if self.seq_index >= count_in_table or table_offset == 0:
            return False
        pair_offset = table_offset + 8 * self.seq_index
        if pair_offset + 8 > len(self.data):
            return False
        count = m2_layout.u32(self.data, pair_offset)
        offset = m2_layout.u32(self.data, pair_offset + 4)
        if count == 0 or offset == 0:
            return False
        if count > MAX_TRACK_ENTRY_COUNT:
            return True
        return self.base + offset + count * element_size > self.anim_size


def sequence_tracks_out_of_range(data: bytes, seq_index: int, anim_data: bytes) -> bool:
    """判断外部序列 seq_index 的骨骼轨道是否在 .anim 里越界。

    客户端按逐序列轨道对表读骨骼 translate/rotate/scale；任一非零键块越过
    .anim 末尾即越界。现代（MAOF）格式不走 M2 轨道偏移，无从校验，视为不越界。
    """
    if anim_data[:4] == ANIM_MODERN_MAGIC:
        return False
    if len(data) < m2_layout.Header.HEADER_SIZE:
        return False
    n_bones, ofs_bones = m2_layout.arr(data, m2_layout.Header.BONES)
    if n_bones == 0 or ofs_bones == 0:
        return False
    bounds = SequenceBounds(
        data=data,
        seq_index=seq_index,
        base=ANIM_FILE_HEADER_SIZE if anim_data[:4] == ANIM_FILE_MAGIC else 0,
        anim_size=len(anim_data),
    )
    for bone in range(n_bones):
        bone_base = ofs_bones + bone * m2_layout.STRIDE_BONE
        if bone_base + m2_layout.STRIDE_BONE > len(data):
            break
        for track_offset, value_size in BONE_TRACK_VALUE_SIZES.items():
            _interp, _gseq, n_times, ofs_times, n_values, ofs_values = struct.unpack_from(
                "<HHIIII", data, bone_base + track_offset
            )
            if bounds.track_out_of_range(n_times, ofs_times, 4):
                return True
            if bounds.track_out_of_range(n_values, ofs_values, value_size):
                return True
    return False
