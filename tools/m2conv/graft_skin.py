"""Parse a .skin file into raw tables, append graft groups, serialize back with the same table order."""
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
    return struct.unpack_from("<10H", rec)


def batch_fields(rec: bytes) -> tuple[int, ...]:
    return struct.unpack_from("<12H", rec)


def trail_index(batches: list[bytes], batch_idx: int) -> int:
    """Trailing-array entry for a batch: one per batch without BATCH_FLAG_NO_TRAIL, in order."""
    return sum(1 for b in batches[:batch_idx] if not (batch_fields(b)[0] & BATCH_FLAG_NO_TRAIL))


@dataclass
class SkinTables:
    lookup: list[int]
    indices: list[int]
    aux: list[int]
    submeshes: list[bytes]
    batches: list[bytes]
    trail: list[bytes]
    head_0x2C: bytes
    head_0x38: bytes

    @classmethod
    def parse(cls, raw: bytes) -> "SkinTables":
        if raw[:4] != SKIN_MAGIC:
            raise ValueError(f"not a skin file: {raw[:4]!r}")
        nT, oT = struct.unpack_from("<II", raw, 0x30)
        nS, oS = struct.unpack_from("<II", raw, 0x1C)
        nK, oK = struct.unpack_from("<II", raw, 0x24)
        nL, oL = struct.unpack_from("<II", raw, 0x04)
        nI, oI = struct.unpack_from("<II", raw, 0x0C)
        nA, oA = struct.unpack_from("<II", raw, 0x14)
        return cls(
            lookup=list(struct.unpack_from(f"<{nL}H", raw, oL)),
            indices=list(struct.unpack_from(f"<{nI}H", raw, oI)),
            aux=list(struct.unpack_from(f"<{nA}I", raw, oA)),
            submeshes=[raw[oS + STRIDE_SUBMESH * i:oS + STRIDE_SUBMESH * (i + 1)] for i in range(nS)],
            batches=[raw[oK + STRIDE_BATCH * i:oK + STRIDE_BATCH * (i + 1)] for i in range(nK)],
            trail=[raw[oT + STRIDE_TRAIL * i:oT + STRIDE_TRAIL * (i + 1)] for i in range(nT)],
            head_0x2C=raw[0x2C:0x30],
            head_0x38=raw[0x38:0x40],
        )

    def windows(self) -> list[tuple[int, int]]:
        return [(f[7], f[7] + f[6]) for f in (submesh_fields(s) for s in self.submeshes)]

    def add_group(self, lookup: list[int], aux: list[int], indices: list[int], submesh: bytes, batch: bytes, trail: bytes) -> None:
        self.lookup += lookup
        self.aux += aux
        self.indices += indices
        self.submeshes.append(submesh)
        self.batches.append(batch)
        if trail:
            self.trail.append(trail)

    def serialize(self) -> bytes:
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
        out[0x2C:0x30] = self.head_0x2C
        out[0x38:0x40] = self.head_0x38
        return bytes(out)
