"""嫁接工具共用的只追加写入器：M2 追加器、轨道深拷贝、aux 打包。"""

from __future__ import annotations

import struct
from collections.abc import Callable

from .layout import NONE

STRIDE_TRACK = 20
EMPTY_TRACK = struct.pack("<HHIIII", 0, NONE, 0, 0, 0, 0)


class Appender:
    """只在尾部追加数据并重指头部字段的字节包装器。"""

    def __init__(self, base: bytes) -> None:
        self.buf = bytearray(base)

    def add(self, data: bytes, align: int = 16) -> int:
        """在末尾追加数据（先按 align 对齐补零），返回新数据的起始偏移。"""
        while len(self.buf) % align:
            self.buf.append(0)
        offset = len(self.buf)
        self.buf += data
        return offset

    def add_table(self, header_field: int, data: bytes, item_size: int) -> int:
        """追加一张表并把 (count, offset) 写回 header_field，返回表偏移。"""
        offset = self.add(data)
        struct.pack_into("<II", self.buf, header_field, len(data) // item_size, offset)
        return offset


def copy_track(ap: Appender, raw: bytes, ofs: int, value_size: int, nseq: int) -> bytes:
    """深拷贝一个数据位于 `raw` 的 20B 轨道，追加到 `ap`。

    返回新记录。支持空、普通（静态）与按序列（count == nseq，成对的 (n, ofs)）布局。
    """
    interp, gseq, tn, to, vn, vo = struct.unpack_from("<HHIIII", raw, ofs)
    if tn == 0 and vn == 0:
        return struct.pack("<HHIIII", interp, gseq, 0, 0, 0, 0)
    per_key = 3 if vn == 3 * tn else 1
    if tn == nseq and vn in (nseq, 3 * nseq):
        pairs = []
        for i in range(tn):
            cnt, sub = struct.unpack_from("<II", raw, to + 8 * i)
            if cnt == 0:
                pairs.append((0, 0))
                continue
            data = raw[sub : sub + cnt * (4 + value_size * per_key)]
            pairs.append((cnt, ap.add(data)))
        table_ofs = ap.add(b"".join(struct.pack("<II", c, o) for c, o in pairs))
        return struct.pack("<HHIIII", interp, gseq, tn, table_ofs, vn, table_ofs)
    times_ofs = ap.add(raw[to : to + 4 * tn])
    vals_ofs = ap.add(raw[vo : vo + value_size * vn])
    return struct.pack("<HHIIII", interp, gseq, tn, times_ofs, vn, vals_ofs)


def aux_value(weights: bytes, bones: bytes, combo_index: dict[int, int]) -> int:
    """Skin aux：每个非零影响的骨窗相对索引，按数组顺序 u8x4。"""
    value = 0
    for i in range(4):
        if weights[i]:
            value |= combo_index[bones[i]] << (8 * i)
    return value


def remap_vertex(
    rec: bytes,
    bone_map: dict[int, int],
    fallback: int,
    xf: Callable[[tuple[float, float, float]], tuple[float, float, float]],
) -> tuple[bytes, int, list[tuple[int, int]], tuple[float, float, float]]:
    """返回 (新的 48B 记录, 影响数, [(weight, bone)], 位置)。

    骨骼会被重映射，位置会被变换。落在同一目标骨骼上的影响合并到第一个槽位
    （权重和保持不变）。
    """
    pos = struct.unpack_from("<3f", rec, 0)
    new_pos = xf(pos)
    out_w = [0] * 4
    out_b = [0] * 4
    slot: dict[int, int] = {}
    for w, b in zip(rec[12:16], rec[16:20]):
        if not w:
            continue
        nb = bone_map.get(b, fallback)
        if nb in slot:
            out_w[slot[nb]] += w
        else:
            slot[nb] = len(slot)
            out_b[slot[nb]] = nb
            out_w[slot[nb]] = w
    out = bytearray(rec)
    struct.pack_into("<3f", out, 0, *new_pos)
    out[12:16] = bytes(out_w)
    out[16:20] = bytes(out_b)
    influences = [(out_w[i], out_b[i]) for i in range(4) if out_w[i]]
    return bytes(out), len(influences), influences, new_pos
