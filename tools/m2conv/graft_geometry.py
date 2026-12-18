"""嫁接几何：三维点变换与包围盒扩展。"""

from __future__ import annotations

import math
import struct

from . import layout as L
from .graft_writer import Appender

AXIS_COUNT = 3
Point = tuple[float, float, float]


def transform_point(p: Point, target: list[float], scale: float, root: list[float]) -> Point:
    """按 target + scale * (p - root) 逐轴变换一个三维点。"""
    return (
        target[0] + scale * (p[0] - root[0]),
        target[1] + scale * (p[1] - root[1]),
        target[2] + scale * (p[2] - root[2]),
    )


def expand_bounds(ap: Appender, positions: list[tuple[float, float, float]], pad: float) -> None:
    """用新增顶点位置（加 pad）扩展头与各动画的包围盒及包围半径。"""
    mn = [min(p[i] for p in positions) - pad for i in range(AXIS_COUNT)]
    mx = [max(p[i] for p in positions) + pad for i in range(AXIS_COUNT)]

    def grow(cur: tuple[float, ...]) -> tuple[float, ...]:
        return tuple(
            min(cur[i], mn[i]) if i < AXIS_COUNT else max(cur[i], mx[i - AXIS_COUNT])
            for i in range(6)
        )

    def radius(box: tuple[float, ...]) -> float:
        return max(
            math.dist((0, 0, 0), c)
            for c in ((box[i], box[j], box[k]) for i in (0, 3) for j in (1, 4) for k in (2, 5))
        )

    box = grow(struct.unpack_from("<6f", ap.buf, L.Header.BBOX))
    struct.pack_into("<6f", ap.buf, L.Header.BBOX, *box)
    old = struct.unpack_from("<f", ap.buf, L.Header.BOUNDING_RADIUS)[0]
    struct.pack_into("<f", ap.buf, L.Header.BOUNDING_RADIUS, max(old, radius(box)))
    n_anim, o_anim = L.arr(bytes(ap.buf), L.Header.ANIMATIONS)
    for i in range(n_anim):
        r = o_anim + L.STRIDE_ANIM * i
        box = grow(struct.unpack_from("<6f", ap.buf, r + 0x20))
        struct.pack_into("<6f", ap.buf, r + 0x20, *box)
        old = struct.unpack_from("<f", ap.buf, r + 0x38)[0]
        struct.pack_into("<f", ap.buf, r + 0x38, max(old, radius(box)))
