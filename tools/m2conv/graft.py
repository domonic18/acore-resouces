"""Graft submeshes (e.g. wings) from a donor M2 onto a host M2 with an append-only rewrite.

Usage: PYTHONPATH=tools python3 -m m2conv.graft spec.json
Spec keys: host_m2, donor_m2, out_dir, host_parent_bone, donor_bones, donor_submeshes,
scale, target_point, [root_point], [texture_dir], [combo_start], [bounds_pad],
[default_anim], [anim_map]  (donor animation id for every embedded host sequence; per host id
overrides).
"""

from __future__ import annotations

import json
import math
import shutil
import struct
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import layout as L
from .graft_anim import GraftAnimError, apply_bone_animation
from .graft_geometry import AXIS_COUNT, Point, expand_bounds, transform_point
from .graft_skin import SkinTables, batch_fields, trail_index
from .graft_tables import HostTables, find_combo_start, resolve_group_tables, write_m2_tables
from .graft_writer import Appender, aux_value, remap_vertex
from .layout import NONE


@dataclass
class GraftSpec:
    """坐骑部件嫁接的 spec（宿主/供体路径、输出目录、骨映射与变换参数）。"""

    host_m2: Path
    donor_m2: Path
    out_dir: Path
    host_parent_bone: int
    donor_bones: list[int]
    donor_submeshes: list[int]
    scale: float
    target_point: list[float]
    root_point: list[float] | None = None
    texture_dir: str = ""
    combo_start: int | None = None
    bounds_pad: float = 0.5
    default_anim: int | str | None = None
    anim_map: dict[int, int | str] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> GraftSpec:
        """从 JSON 文件读取并构造 GraftSpec。"""
        d = json.loads(Path(path).read_text())
        return cls(
            host_m2=Path(d["host_m2"]),
            donor_m2=Path(d["donor_m2"]),
            out_dir=Path(d["out_dir"]),
            host_parent_bone=int(d["host_parent_bone"]),
            donor_bones=list(d["donor_bones"]),
            donor_submeshes=list(d["donor_submeshes"]),
            scale=float(d["scale"]),
            target_point=list(d["target_point"]),
            root_point=list(d["root_point"]) if d.get("root_point") else None,
            texture_dir=d.get("texture_dir", ""),
            combo_start=d.get("combo_start"),
            bounds_pad=float(d.get("bounds_pad", 0.5)),
            default_anim=d.get("default_anim"),
            anim_map={
                int(k): (int(v) if isinstance(v, int) else str(v))
                for k, v in d.get("anim_map", {}).items()
            },
        )


@dataclass
class Group:
    """一个被嫁接供体子网格的索引顺序、重映射顶点、批次与表索引。"""

    donor_submesh: int
    order: list[int]
    tris: list[int]
    batch: tuple[int, ...]
    trail: bytes
    combo: list[int] = field(default_factory=list)
    combo_base: int = 0
    influences: list[list[tuple[int, int]]] = field(default_factory=list)
    positions: list[tuple[float, float, float]] = field(default_factory=list)
    vbytes: list[bytes] = field(default_factory=list)
    vstart: int = 0
    tex_combo: int = -1
    tex_records: list[int] = field(default_factory=list)
    material: int = -1
    color: int = NONE
    tex_weight: int = NONE


def host_skin_paths(spec: GraftSpec) -> list[tuple[str, Path]]:
    """返回宿主 M2 各 skin 视图的 (两位标签, 路径)，缺失即报错。"""
    with spec.host_m2.open("rb") as fh:
        n_views = struct.unpack_from("<I", fh.read(L.Header.NUM_VIEWS + 4), L.Header.NUM_VIEWS)[0]
    paths = [
        (tag, spec.host_m2.parent / f"{spec.host_m2.stem}{tag}.skin")
        for tag in (f"{i:02d}" for i in range(n_views))
    ]
    missing = [str(p) for _, p in paths if not p.exists()]
    if missing:
        raise SystemExit(f"missing skin views: {missing}")
    return paths


def extract_groups(
    spec: GraftSpec,
    donor_raw: bytes,
    donor_skin: SkinTables,
    bone_map: dict[int, int],
    xf: Callable[[Point], Point],
) -> list[Group]:
    """从供体子网格提取顶点顺序、重映射顶点与批次信息，返回 Group 列表。"""
    _, dov = L.arr(donor_raw, L.Header.VERTICES)
    groups = []
    for sub_idx in spec.donor_submeshes:
        sub = struct.unpack_from("<10H", donor_skin.submeshes[sub_idx])
        batch_idx = next(
            i for i, b in enumerate(donor_skin.batches) if batch_fields(b)[2] == sub_idx
        )
        group = Group(
            sub_idx,
            [],
            [],
            batch_fields(donor_skin.batches[batch_idx]),
            donor_skin.trail[trail_index(donor_skin.batches, batch_idx)],
        )
        first_use: dict[int, int] = {}
        for t in range(sub[4], sub[4] + sub[5], 3):
            for k in range(3):
                g = donor_skin.lookup[donor_skin.indices[t + k]]
                if g not in first_use:
                    first_use[g] = len(group.order)
                    group.order.append(g)
                group.tris.append(first_use[g])
        for dgi in group.order:
            rec = donor_raw[dov + L.STRIDE_VERTEX * dgi : dov + L.STRIDE_VERTEX * (dgi + 1)]
            vrec, _, influences, pos = remap_vertex(rec, bone_map, spec.host_parent_bone, xf)
            group.vbytes.append(vrec)
            group.influences.append(influences)
            group.positions.append(pos)
            for _, b in influences:
                if b not in group.combo:
                    group.combo.append(b)
        groups.append(group)
    return groups


def build_skin(skin: SkinTables, groups: list[Group], center_bone: int) -> bytes:
    """把嫁接的 Group 追加到 skin 表并序列化整个 skin 文件。"""
    for g in groups:
        n = len(g.positions)
        center = [sum(p[i] for p in g.positions) / n for i in range(3)]
        lo = [min(p[i] for p in g.positions) for i in range(3)]
        hi = [max(p[i] for p in g.positions) for i in range(3)]
        sort_center = [(lo[i] + hi[i]) / 2 for i in range(3)]
        combo_index = {b: k for k, b in enumerate(g.combo)}
        sect = len(skin.submeshes)
        vstart = len(skin.lookup)
        batch = list(g.batch)
        batch[2], batch[4], batch[5], batch[8], batch[10] = (
            sect,
            g.color,
            g.material,
            g.tex_combo,
            g.tex_weight,
        )
        skin.add_group(
            lookup=[g.vstart + i for i in range(n)],
            aux=[aux_value(g.vbytes[i][12:16], g.vbytes[i][16:20], combo_index) for i in range(n)],
            indices=[vstart + i for i in g.tris],
            submesh=struct.pack(
                "<10H3f3ff",
                0,
                0,
                vstart,
                n,
                len(skin.indices),
                len(g.tris),
                len(g.combo),
                g.combo_base,
                max(len(x) for x in g.influences),
                center_bone,
                *center,
                *sort_center,
                max(math.dist(sort_center, p) for p in g.positions),
            ),
            batch=struct.pack("<12H", *batch),
            trail=struct.pack(
                "<I4H", struct.unpack_from("<I", g.trail)[0], sect, g.tex_records[0], g.color, 0
            )
            if g.trail
            else b"",
        )
    return skin.serialize()


def run(spec: GraftSpec) -> dict[str, object]:
    """执行一次嫁接：读取输入、构建各类表、写出 M2/skin/贴图并返回报告。"""
    host_raw = spec.host_m2.read_bytes()
    donor_raw = spec.donor_m2.read_bytes()
    donor_skin = SkinTables.parse(
        (spec.donor_m2.parent / f"{spec.donor_m2.stem}00.skin").read_bytes()
    )
    skins = {tag: SkinTables.parse(p.read_bytes()) for tag, p in host_skin_paths(spec)}
    nb = L.arr(host_raw, L.Header.BONES)[0]
    bone_map = {d: nb + k for k, d in enumerate(spec.donor_bones)}

    _, dob = L.arr(donor_raw, L.Header.BONES)
    roots = [
        d
        for d in spec.donor_bones
        if struct.unpack_from("<h", donor_raw, dob + L.STRIDE_BONE * d + 8)[0]
        not in spec.donor_bones
    ]
    root_point = spec.root_point
    if root_point is None:
        pivots = [
            struct.unpack_from("<3f", donor_raw, dob + L.STRIDE_BONE * d + 0x4C) for d in roots
        ]
        root_point = [sum(p[i] for p in pivots) / len(pivots) for i in range(AXIS_COUNT)]
        spec.root_point = root_point

    def xf(p: Point) -> Point:
        return transform_point(p, spec.target_point, spec.scale, root_point)

    groups = extract_groups(spec, donor_raw, donor_skin, bone_map, xf)
    vcursor = L.arr(host_raw, L.Header.VERTICES)[0]
    for g in groups:
        g.vstart = vcursor
        vcursor += len(g.order)

    combo_base = (
        spec.combo_start
        if spec.combo_start is not None
        else find_combo_start(list(skins.values()), sum(len(g.combo) for g in groups))
    )
    for g in groups:
        g.combo_base = combo_base
        combo_base += len(g.combo)

    ap = Appender(host_raw)
    host = HostTables.read(host_raw)
    resolve_group_tables(
        ap, host, donor_raw, groups, spec, donor_nseq=L.arr(donor_raw, L.Header.ANIMATIONS)[0]
    )
    write_m2_tables(ap, host, donor_raw, groups, spec, bone_map, groups[0].combo_base)
    anim = None
    if spec.default_anim is not None:
        anim = apply_bone_animation(ap, donor_raw, bone_map, spec.anim_map, spec.default_anim)
    expand_bounds(ap, [p for g in groups for p in g.positions], spec.bounds_pad)

    spec.out_dir.mkdir(parents=True, exist_ok=True)
    for tag, skin in skins.items():
        (spec.out_dir / f"{spec.host_m2.stem}{tag}.skin").write_bytes(
            build_skin(skin, groups, spec.host_parent_bone)
        )
    m2_out = spec.out_dir / spec.host_m2.name
    m2_out.write_bytes(bytes(ap.buf))
    copied = []
    for _, name in zip(host.new_tex, host.new_names):
        src = spec.donor_m2.parent / name.rstrip(b"\0").split(b"\\")[-1].decode("ascii")
        if src.exists():
            shutil.copy2(src, spec.out_dir / src.name)
            copied.append(src.name)
    return {
        "m2": str(m2_out),
        "size": len(ap.buf),
        "root_point": spec.root_point,
        "groups": [
            {
                "submesh": g.donor_submesh,
                "verts": len(g.order),
                "tris": len(g.tris) // 3,
                "vstart": g.vstart,
                "combo": g.combo,
                "combo_base": g.combo_base,
                "tex_combo": g.tex_combo,
                "tex_records": g.tex_records,
                "material": g.material,
                "color": g.color,
                "tex_weight": g.tex_weight,
            }
            for g in groups
        ],
        "bone_map": bone_map,
        "textures_copied": copied,
        "animation": anim,
        "skins": {
            tag: {"submeshes": len(s.submeshes), "batches": len(s.batches), "trail": len(s.trail)}
            for tag, s in skins.items()
        },
    }


def main(argv: list[str]) -> None:
    """命令行入口：读取 spec 文件路径并执行嫁接。"""
    try:
        report = run(GraftSpec.load(Path(argv[1])))
    except GraftAnimError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv)
