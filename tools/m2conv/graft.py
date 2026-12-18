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
from dataclasses import dataclass, field
from pathlib import Path

from . import layout as L
from .graft_anim import GraftAnimError, apply_bone_animation
from .graft_skin import SkinTables, batch_fields, trail_index
from .graft_writer import EMPTY_TRACK, Appender, aux_value, copy_track, remap_vertex
from .layout import NONE

AUX_SLOT_LIMIT = 256


@dataclass
class GraftSpec:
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
    spec: GraftSpec, donor_raw: bytes, donor_skin: SkinTables, bone_map: dict[int, int], xf
) -> list[Group]:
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


def find_combo_start(skins: list[SkinTables], needed: int) -> int:
    used: set[int] = set()
    for sk in skins:
        for a, b in sk.windows():
            used.update(range(a, b))
    run = 0
    for i in range(AUX_SLOT_LIMIT - needed + 1):
        run = run + 1 if i not in used else 0
        if run == needed:
            return i - needed + 1
    raise SystemExit(f"no free bone_lookup window of {needed} slots below {AUX_SLOT_LIMIT}")


@dataclass
class HostTables:
    raw: bytes
    tex_lookup: list[int]
    transp_lookup: list[int]
    n_colors: int
    n_transp: int
    mats: list[bytes]
    new_tex: list[bytes] = field(default_factory=list)
    new_names: list[bytes] = field(default_factory=list)
    new_mats: list[bytes] = field(default_factory=list)
    new_colors: list[bytes] = field(default_factory=list)
    new_transp: list[bytes] = field(default_factory=list)
    tex_keys: dict[tuple, int] = field(default_factory=dict)

    @classmethod
    def read(cls, raw: bytes) -> HostTables:
        ntlk, otlk = L.arr(raw, L.Header.TEXTURE_LOOKUP)
        ntrl, otrl = L.arr(raw, L.Header.TRANSPARENCY_LOOKUP)
        nmat, omat = L.arr(raw, L.Header.MATERIALS)
        return cls(
            raw=raw,
            tex_lookup=list(struct.unpack_from(f"<{ntlk}H", raw, otlk)),
            transp_lookup=list(struct.unpack_from(f"<{ntrl}H", raw, otrl)),
            n_colors=L.arr(raw, L.Header.COLORS)[0],
            n_transp=L.arr(raw, L.Header.TEXTURE_WEIGHTS)[0],
            mats=[raw[omat + 4 * i : omat + 4 * (i + 1)] for i in range(nmat)],
        )

    def texture_record(self, donor_raw: bytes, donor_idx: int, texture_dir: str) -> int:
        _, dot = L.arr(donor_raw, L.Header.TEXTURES)
        t, fl, nn, no = struct.unpack_from("<iiII", donor_raw, dot + L.STRIDE_TEXTURE * donor_idx)
        base = donor_raw[no : no + nn].rstrip(b"\0").replace(b"/", b"\\").split(b"\\")[-1]
        name = (texture_dir.encode("ascii") + b"\\" if texture_dir else b"") + base + b"\0"
        key = (t, fl, name)
        if key not in self.tex_keys:
            self.tex_keys[key] = L.arr(self.raw, L.Header.TEXTURES)[0] + len(self.new_tex)
            self.new_names.append(name)
            self.new_tex.append(struct.pack("<iiII", t, fl, len(name), 0xFFFFFFFF))
        return self.tex_keys[key]

    def material_record(self, donor_raw: bytes, donor_idx: int) -> int:
        _, dmat = L.arr(donor_raw, L.Header.MATERIALS)
        rec = donor_raw[
            dmat + L.STRIDE_MATERIAL * donor_idx : dmat + L.STRIDE_MATERIAL * (donor_idx + 1)
        ]
        pool = self.mats + self.new_mats
        if rec not in pool:
            self.new_mats.append(rec)
            return len(pool)
        return pool.index(rec)


def resolve_group_tables(
    ap: Appender,
    host: HostTables,
    donor_raw: bytes,
    groups: list[Group],
    spec: GraftSpec,
    donor_nseq: int,
) -> None:
    dntlk = L.arr(donor_raw, L.Header.TEXTURE_LOOKUP)[1]
    dntrl = L.arr(donor_raw, L.Header.TRANSPARENCY_LOOKUP)[1]
    docol = L.arr(donor_raw, L.Header.COLORS)[1]
    dotr = L.arr(donor_raw, L.Header.TEXTURE_WEIGHTS)[1]
    for g in groups:
        b = g.batch
        g.tex_combo = len(host.tex_lookup)
        for k in range(b[7]):
            g.tex_records.append(
                host.texture_record(
                    donor_raw,
                    struct.unpack_from("<H", donor_raw, dntlk + 2 * (b[8] + k))[0],
                    spec.texture_dir,
                )
            )
        host.tex_lookup += g.tex_records
        g.material = host.material_record(donor_raw, b[5])
        if b[4] != NONE:
            g.color = host.n_colors + len(host.new_colors)
            base = docol + 40 * b[4]
            host.new_colors.append(
                copy_track(ap, donor_raw, base, 12, donor_nseq)
                + copy_track(ap, donor_raw, base + 20, 4, donor_nseq)
            )
        if b[10] != NONE:
            g.tex_weight = len(host.transp_lookup)
            rec_idx = struct.unpack_from("<H", donor_raw, dntrl + 2 * b[10])[0]
            host.transp_lookup.append(host.n_transp + len(host.new_transp))
            host.new_transp.append(
                copy_track(ap, donor_raw, dotr + L.STRIDE_TRACK * rec_idx, 4, donor_nseq)
            )


def write_m2_tables(
    ap: Appender,
    host: HostTables,
    donor_raw: bytes,
    groups: list[Group],
    spec: GraftSpec,
    bone_map: dict[int, int],
    combo_base: int,
) -> None:
    raw = host.raw
    nv, ov = L.arr(raw, L.Header.VERTICES)
    nb, ob = L.arr(raw, L.Header.BONES)
    _, dob = L.arr(donor_raw, L.Header.BONES)
    root_point = spec.root_point
    if root_point is None:
        raise ValueError("spec.root_point must be resolved before writing tables")

    def xf(p):
        return tuple(spec.target_point[i] + spec.scale * (p[i] - root_point[i]) for i in range(3))

    ap.add_table(
        L.Header.VERTICES,
        raw[ov : ov + L.STRIDE_VERTEX * nv] + b"".join(vb for g in groups for vb in g.vbytes),
        L.STRIDE_VERTEX,
    )
    bones = bytearray(raw[ob : ob + L.STRIDE_BONE * nb])
    for d in spec.donor_bones:
        rec = bytearray(donor_raw[dob + L.STRIDE_BONE * d : dob + L.STRIDE_BONE * (d + 1)])
        struct.pack_into("<i", rec, 0, -1)
        parent = struct.unpack_from("<h", donor_raw, dob + L.STRIDE_BONE * d + 8)[0]
        struct.pack_into("<h", rec, 8, bone_map.get(parent, spec.host_parent_bone))
        rec[0x10:0x4C] = EMPTY_TRACK * 3
        struct.pack_into(
            "<3f",
            rec,
            0x4C,
            *xf(struct.unpack_from("<3f", donor_raw, dob + L.STRIDE_BONE * d + 0x4C)),
        )
        bones += rec
    ap.add_table(L.Header.BONES, bytes(bones), L.STRIDE_BONE)

    tex_records = []
    for tex_rec, name in zip(host.new_tex, host.new_names):
        tex_records.append(tex_rec[:12] + struct.pack("<I", ap.add(name)))
    nt, ot = L.arr(raw, L.Header.TEXTURES)
    ap.add_table(
        L.Header.TEXTURES,
        raw[ot : ot + L.STRIDE_TEXTURE * nt] + b"".join(tex_records),
        L.STRIDE_TEXTURE,
    )
    ap.add_table(
        L.Header.TEXTURE_LOOKUP, struct.pack(f"<{len(host.tex_lookup)}H", *host.tex_lookup), 2
    )

    nmat, omat = L.arr(raw, L.Header.MATERIALS)
    ap.add_table(L.Header.MATERIALS, raw[omat : omat + 4 * nmat] + b"".join(host.new_mats), 4)
    ncol, ocol = L.arr(raw, L.Header.COLORS)
    ap.add_table(L.Header.COLORS, raw[ocol : ocol + 40 * ncol] + b"".join(host.new_colors), 40)
    ntr, otr = L.arr(raw, L.Header.TEXTURE_WEIGHTS)
    ap.add_table(
        L.Header.TEXTURE_WEIGHTS,
        raw[otr : otr + L.STRIDE_TRACK * ntr] + b"".join(host.new_transp),
        L.STRIDE_TRACK,
    )
    ap.add_table(
        L.Header.TRANSPARENCY_LOOKUP,
        struct.pack(f"<{len(host.transp_lookup)}H", *host.transp_lookup),
        2,
    )

    nl, ol = L.arr(raw, L.Header.BONE_LOOKUP)
    data = b"".join(struct.pack("<H", b) for g in groups for b in g.combo)
    end = combo_base + len(data) // 2
    if end > AUX_SLOT_LIMIT:
        raise SystemExit(f"combo window {combo_base}..{end} exceeds aux u8 limit")
    if end <= nl:
        ap.buf[ol + 2 * combo_base : ol + 2 * end] = data
    else:
        table = bytearray(raw[ol : ol + 2 * nl]) + bytearray(2 * (end - nl))
        table[2 * combo_base : 2 * end] = data
        ap.add_table(L.Header.BONE_LOOKUP, bytes(table), 2)


def expand_bounds(ap: Appender, positions: list[tuple[float, float, float]], pad: float) -> None:
    mn = [min(p[i] for p in positions) - pad for i in range(3)]
    mx = [max(p[i] for p in positions) + pad for i in range(3)]

    def grow(cur: tuple[float, ...]) -> tuple[float, ...]:
        return tuple(min(cur[i], mn[i]) if i < 3 else max(cur[i], mx[i - 3]) for i in range(6))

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


def build_skin(skin: SkinTables, groups: list[Group], center_bone: int) -> bytes:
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


def run(spec: GraftSpec) -> dict:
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
    if spec.root_point is None:
        pivots = [
            struct.unpack_from("<3f", donor_raw, dob + L.STRIDE_BONE * d + 0x4C) for d in roots
        ]
        spec.root_point = [sum(p[i] for p in pivots) / len(pivots) for i in range(3)]
    root_point = spec.root_point

    def xf(p):
        return tuple(spec.target_point[i] + spec.scale * (p[i] - root_point[i]) for i in range(3))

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
    try:
        report = run(GraftSpec.load(Path(argv[1])))
    except GraftAnimError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv)
