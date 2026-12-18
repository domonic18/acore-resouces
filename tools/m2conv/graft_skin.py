"""Parse a .skin file into raw tables, append graft groups, serialize back in the same order."""

from __future__ import annotations

import struct
from dataclasses import dataclass

SKIN_MAGIC = b"SKIN"
HEADER_SIZE = 0x40
STRIDE_SUBMESH = 48
STRIDE_BATCH = 24
STRIDE_TRAIL = 12
BATCH_FLAG_NO_TRAIL = 0x100


def submesh_fields(rec: bytes) -> tuple[int, ...]:
    """把子网格记录头部解包为 10 个 u16 字段。"""
    return struct.unpack_from("<10H", rec)


def batch_fields(rec: bytes) -> tuple[int, ...]:
    """把批次记录解包为 12 个 u16 字段。"""
    return struct.unpack_from("<12H", rec)


def trail_index(batches: list[bytes], batch_idx: int) -> int:
    """Trailing-array entry for a batch: one per batch without BATCH_FLAG_NO_TRAIL, in order."""
    return sum(1 for b in batches[:batch_idx] if not (batch_fields(b)[0] & BATCH_FLAG_NO_TRAIL))


@dataclass
class SkinTables:
    """SKIN 文件的原始表集合，按原顺序解析、追加并序列化回去。"""

    lookup: list[int]
    indices: list[int]
    aux: list[int]
    submeshes: list[bytes]
    batches: list[bytes]
    trail: list[bytes]
    head_0x2c: bytes
    head_0x38: bytes

    @classmethod
    def parse(cls, raw: bytes) -> SkinTables:
        """从 SKIN 文件字节解析出各表原始数据，魔数不符时抛出 ValueError。"""
        if raw[:4] != SKIN_MAGIC:
            raise ValueError(f"not a skin file: {raw[:4]!r}")
        n_trail, o_trail = struct.unpack_from("<II", raw, 0x30)
        n_sub, o_sub = struct.unpack_from("<II", raw, 0x1C)
        n_batch, o_batch = struct.unpack_from("<II", raw, 0x24)
        n_lookup, o_lookup = struct.unpack_from("<II", raw, 0x04)
        n_index, o_index = struct.unpack_from("<II", raw, 0x0C)
        n_aux, o_aux = struct.unpack_from("<II", raw, 0x14)
        return cls(
            lookup=list(struct.unpack_from(f"<{n_lookup}H", raw, o_lookup)),
            indices=list(struct.unpack_from(f"<{n_index}H", raw, o_index)),
            aux=list(struct.unpack_from(f"<{n_aux}I", raw, o_aux)),
            submeshes=[
                raw[o_sub + STRIDE_SUBMESH * i : o_sub + STRIDE_SUBMESH * (i + 1)]
                for i in range(n_sub)
            ],
            batches=[
                raw[o_batch + STRIDE_BATCH * i : o_batch + STRIDE_BATCH * (i + 1)]
                for i in range(n_batch)
            ],
            trail=[
                raw[o_trail + STRIDE_TRAIL * i : o_trail + STRIDE_TRAIL * (i + 1)]
                for i in range(n_trail)
            ],
            head_0x2c=raw[0x2C:0x30],
            head_0x38=raw[0x38:0x40],
        )

    def windows(self) -> list[tuple[int, int]]:
        """返回每个子网格的骨骼组合窗口 (bone_combo_index, 窗口结束位置)。"""
        return [(f[7], f[7] + f[6]) for f in (submesh_fields(s) for s in self.submeshes)]

    def add_group(  # noqa: PLR0913  # 一组固定六段数据，保持调用方关键字签名不变
        self,
        lookup: list[int],
        aux: list[int],
        indices: list[int],
        submesh: bytes,
        batch: bytes,
        trail: bytes,
    ) -> None:
        """向各表追加一组数据：lookup/aux/indices 与子网格、批次、可选 trail。"""
        self.lookup += lookup
        self.aux += aux
        self.indices += indices
        self.submeshes.append(submesh)
        self.batches.append(batch)
        if trail:
            self.trail.append(trail)

    def serialize(self) -> bytes:
        """按解析时的顺序把各表写回 SKIN 文件字节。"""
        out = bytearray(HEADER_SIZE)
        out[:4] = SKIN_MAGIC

        def put(field: int, data: bytes, item_size: int) -> None:
            while len(out) % 16:
                out.append(0)
            struct.pack_into("<II", out, field, len(data) // item_size, len(out))
            out.extend(data)

        put(0x04, struct.pack(f"<{len(self.lookup)}H", *self.lookup), 2)
        put(0x0C, struct.pack(f"<{len(self.indices)}H", *self.indices), 2)
        put(0x14, struct.pack(f"<{len(self.aux)}I", *self.aux), 4)
        put(0x1C, b"".join(self.submeshes), STRIDE_SUBMESH)
        put(0x24, b"".join(self.batches), STRIDE_BATCH)
        put(0x30, b"".join(self.trail), STRIDE_TRAIL)
        out[0x2C:0x30] = self.head_0x2c
        out[0x38:0x40] = self.head_0x38
        return bytes(out)
