"""嫁接表解析与回写：宿主表快照、纹理/材质/颜色/权重登记与骨窗表追加。"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from . import layout as L
from .graft_geometry import Point, transform_point
from .graft_skin import SkinTables
from .graft_writer import EMPTY_TRACK, Appender, copy_track
from .layout import NONE

if TYPE_CHECKING:
    from .graft import GraftSpec, Group

AUX_SLOT_LIMIT = 256


def find_combo_start(skins: list[SkinTables], needed: int) -> int:
    """在 skin 骨窗未占用的区间里找长度为 needed 的连续 aux 槽位起点。"""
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
    """宿主 M2 的表快照及追加新记录时的去重缓存。"""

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
    tex_keys: dict[tuple[int, int, bytes], int] = field(default_factory=dict)

    @classmethod
    def read(cls, raw: bytes) -> HostTables:
        """解析宿主 M2 的纹理/透明/材质/颜色/权重表。"""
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
        """把供体纹理记录（可选重定向目录）登记到宿主，返回新索引。"""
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
        """把供体材质记录登记到宿主，返回去重后的材质索引。"""
        _, dmat = L.arr(donor_raw, L.Header.MATERIALS)
        rec = donor_raw[
            dmat + L.STRIDE_MATERIAL * donor_idx : dmat + L.STRIDE_MATERIAL * (donor_idx + 1)
        ]
        pool = self.mats + self.new_mats
        if rec not in pool:
            self.new_mats.append(rec)
            return len(pool)
        return pool.index(rec)


def resolve_group_tables(  # noqa: PLR0913  # 表解析需要宿主/供体/分组/spec 与 appender 显式传入
    ap: Appender,
    host: HostTables,
    donor_raw: bytes,
    groups: list[Group],
    spec: GraftSpec,
    donor_nseq: int,
) -> None:
    """为每个 Group 追加纹理/材质/颜色/权重记录并填好表索引。"""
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


def write_m2_tables(  # noqa: PLR0913  # 表回写需要宿主/供体/分组/spec/骨映射/骨窗起点显式传入
    ap: Appender,
    host: HostTables,
    donor_raw: bytes,
    groups: list[Group],
    spec: GraftSpec,
    bone_map: dict[int, int],
    combo_base: int,
) -> None:
    """把顶点、骨骼、纹理、材质、颜色、权重与骨窗表追加写回宿主 M2。"""
    raw = host.raw
    nv, ov = L.arr(raw, L.Header.VERTICES)
    nb, ob = L.arr(raw, L.Header.BONES)
    _, dob = L.arr(donor_raw, L.Header.BONES)
    root_point = spec.root_point
    if root_point is None:
        raise ValueError("spec.root_point must be resolved before writing tables")

    def xf(p: Point) -> Point:
        return transform_point(p, spec.target_point, spec.scale, root_point)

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
