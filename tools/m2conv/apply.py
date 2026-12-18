"""m2i -> M2 v264 merge-back (apply).

Strategy: append-writer. Existing tables are never moved (embedded animation
data keeps valid offsets); vertex/bone/attachment records are patched in
place. Only a changed attachment id-set triggers a table rebuild at EOF with
header 0xF0/0xF8 re-pointed.

v1 scope (by design):
- patches: vertex pos/weights/bones, bone pivot/parent/flags/submesh/crc,
  attachment bone/pos
- does NOT patch: normals, UVs, tracks, materials, batches, skin file,
  bounding volumes (stale bbox warning emitted)
- refuses: bone count change, per-submesh vertex count change
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

from . import layout as L
from .apply_match import ApplyError, match_vertices
from .m2i import M2IAttachment, M2IFile, M2IMesh, read_m2i
from .model import M2Model, Skin, Submesh, read_m2

POS_EPSILON = 1e-5


@dataclass
class ApplyReport:
    """回写结果统计：各表补丁计数、挂点表重建标志与警告列表。"""

    patched_vertices: int = 0
    moved_vertices: int = 0
    patched_bones: int = 0
    moved_bones: int = 0
    patched_attachments: int = 0
    rebuilt_attachments: bool = False
    warnings: list[str] = field(default_factory=list)


def _check_triangles(
    skin: Skin,
    submesh: Submesh,
    submesh_index: int,
    mapping: dict[int, int],
    m2i_mesh: M2IMesh,
) -> None:
    """Mapped triangle multiset must equal the original local triangle multiset.

    skin.indices hold GLOBAL skin-vertex indices; the local form subtracts
    the submesh vertex_start (validated corpus-wide, 612 files).
    """
    orig: set[tuple[int, ...]] = set()
    for k in range(submesh.index_start, submesh.index_start + submesh.index_count, 3):
        orig.add(tuple(sorted(i - submesh.vertex_start for i in skin.indices[k : k + 3])))
    mapped: set[tuple[int, ...]] = set()
    for tri in m2i_mesh.triangles:
        mapped.add(tuple(sorted(mapping[t] for t in tri)))
    if orig != mapped:
        raise ApplyError(
            f"submesh {submesh_index}: triangle set changed after roundtrip "
            f"({len(orig)} vs {len(mapped)} unique); topology edits are not supported in v1"
        )


def _rig_changed(
    orig_weights: tuple[int, ...],
    orig_bones: tuple[int, ...],
    new_weights: tuple[int, ...],
    new_bones: tuple[int, ...],
) -> bool:
    """True unless the change is pure weight-renormalization noise.

    The fork exporter recomputes weights as int(w/sum*255) then tops up to
    255, so an untouched vertex drifts by ±1 per component with equal sum.
    """
    if tuple(orig_bones) != tuple(new_bones):
        return True
    if sum(orig_weights) != sum(new_weights):
        return True
    return any(abs(a - b) > 1 for a, b in zip(orig_weights, new_weights))


def _patch_vertices(
    model: M2Model,
    submesh: Submesh,
    mapping: dict[int, int],
    m2i_mesh: M2IMesh,
    report: ApplyReport,
) -> None:
    """将 m2i 顶点的原位位置/权重/骨骼改动写回 M2 原始顶点记录。"""
    skin = model.skin
    for mi, mv in enumerate(m2i_mesh.vertices):
        local = mapping[mi]
        global_index = skin.vertices[submesh.vertex_start + local]
        orig = model.vertices[global_index]
        moved = any(abs(a - b) > POS_EPSILON for a, b in zip(orig.pos, mv.pos))
        rig_changed = _rig_changed(orig.weights, orig.bone_indices, mv.weights, mv.bones)
        if not moved and not rig_changed:
            continue
        v = model.vertices_ofs + global_index * L.STRIDE_VERTEX
        struct.pack_into("<3f", model.raw, v, *mv.pos)
        struct.pack_into("<4B", model.raw, v + 12, *mv.weights)
        struct.pack_into("<4B", model.raw, v + 16, *mv.bones)
        report.patched_vertices += 1
        if moved:
            report.moved_vertices += 1


def _patch_bones(model: M2Model, m2i: M2IFile, report: ApplyReport) -> None:
    """将 m2i 骨骼的位置/父级/子网格/名称 CRC/标志原位写回 M2 骨骼表。"""
    nbones = len(model.bones)
    if len(m2i.bones) != nbones:
        raise ApplyError(
            f"bone count changed ({nbones} -> {len(m2i.bones)}); "
            f"add/remove bones is not supported in v1"
        )
    by_index = {b.index: b for b in m2i.bones}
    if len(by_index) != len(m2i.bones):
        raise ApplyError("m2i contains duplicate bone indices")
    for bone in model.bones:
        mb = by_index.get(bone.index)
        if mb is None:
            raise ApplyError(f"m2i is missing bone index {bone.index}")
        changed = False
        b = model.bones_ofs + bone.index * L.STRIDE_BONE
        if any(abs(a - c) > POS_EPSILON for a, c in zip(bone.pivot, mb.position)):
            struct.pack_into("<3f", model.raw, b + L.BONE_PIVOT, *mb.position)
            report.moved_bones += 1
            changed = True
        crc = ((mb.unknown1 & 0xFFFF) << 16) | (mb.unknown0 & 0xFFFF)
        # key_bone_id is not carried by m2i and is never patched
        fields = [
            (L.BONE_PARENT, "<h", mb.parent),
            (L.BONE_SUBMESH, "<H", mb.submesh_id),
            (L.BONE_NAME_CRC, "<I", crc),
            (L.BONE_FLAGS, "<I", mb.flags),
        ]
        for off, fmt, value in fields:
            cur = struct.unpack_from(fmt, model.raw, b + off)[0]
            if cur != value:
                struct.pack_into(fmt, model.raw, b + off, value)
                changed = True
        if changed:
            report.patched_bones += 1


def _patch_attachments(model: M2Model, m2i: M2IFile, report: ApplyReport) -> None:
    """挂点 id 集合不变时原位补写父骨骼与位置；集合变化则重建挂点表。"""
    m2i_atts = {a.id: a for a in m2i.attachments}
    orig_ids = {a.id for a in model.attachments}
    if set(m2i_atts) != orig_ids or len(m2i_atts) != len(m2i.attachments):
        _rebuild_attachments(model, m2i.attachments, report)
        return
    for att in model.attachments:
        ma = m2i_atts[att.id]
        base = _attachment_ofs(model, att.record_index)
        changed = False
        if att.bone != ma.parent:
            if not 0 <= ma.parent < len(model.bones):
                raise ApplyError(f"attachment {att.id}: parent bone {ma.parent} out of range")
            struct.pack_into("<H", model.raw, base + L.ATT_BONE, ma.parent)
            changed = True
        if any(abs(x - y) > POS_EPSILON for x, y in zip(att.pos, ma.position)):
            struct.pack_into("<3f", model.raw, base + L.ATT_POS, *ma.position)
            changed = True
        if changed:
            report.patched_attachments += 1


def _attachment_ofs(model: M2Model, record_index: int) -> int:
    """返回第 record_index 条挂点记录在 M2 原始字节中的偏移。"""
    _, ofs = L.arr(model.raw, L.Header.ATTACHMENTS)
    return ofs + record_index * L.STRIDE_ATTACHMENT


def _rebuild_attachments(
    model: M2Model, attachments: list[M2IAttachment], report: ApplyReport
) -> None:
    """Attachment id-set changed: append new records + lookup at EOF, re-point header."""
    raw = model.raw
    orig_by_id = {a.id: a for a in model.attachments}
    rec_ofs = (len(raw) + 3) & ~3
    rec_bytes = bytearray()
    for a in attachments:
        if not 0 <= a.parent < len(model.bones):
            raise ApplyError(f"attachment {a.id}: parent bone {a.parent} out of range")
        prev = orig_by_id.get(a.id)
        unknown = prev.unknown if prev else 0
        track = prev.animate_track_raw if prev else b"\x00" * 20
        rec_bytes += struct.pack("<IHH3f20s", a.id, a.parent, unknown, *a.position, track)
    max_id = max((a.id for a in attachments), default=0)
    index_by_id = {a.id: i for i, a in enumerate(attachments)}
    lut = [index_by_id.get(i, 0xFFFF) for i in range(max_id + 1)]
    raw += b"\x00" * (rec_ofs - len(raw))  # records must land exactly at rec_ofs
    raw += bytes(rec_bytes)
    lut_ofs = (len(raw) + 3) & ~3
    raw += b"\x00" * (lut_ofs - len(raw))
    lut_bytes = struct.pack(f"<{len(lut)}H", *lut)
    raw += bytes(lut_bytes)
    struct.pack_into("<II", raw, L.Header.ATTACHMENTS, len(attachments), rec_ofs)
    struct.pack_into("<II", raw, L.Header.ATTACHMENT_LOOKUP, len(lut), lut_ofs)
    report.rebuilt_attachments = True


def apply_m2i(m2_path: str | Path, m2i_path: str | Path) -> ApplyReport:
    """Merge an (edited) m2i back into the original M2 file. Returns ApplyReport."""
    model = read_m2(m2_path)
    m2i = read_m2i(m2i_path)
    report = ApplyReport()
    skin = model.skin
    for mi, mesh in enumerate(m2i.meshes):
        submesh_index = mesh.original_mesh_index
        if not 0 <= submesh_index < len(skin.submeshes):
            raise ApplyError(f"m2i mesh {mi}: OriginalMeshIndex {submesh_index} out of range")
        submesh = skin.submeshes[submesh_index]
        orig_verts = [
            model.vertices[skin.vertices[k]]
            for k in range(submesh.vertex_start, submesh.vertex_start + submesh.vertex_count)
        ]
        mapping = match_vertices(orig_verts, mesh.vertices, submesh_index)
        _check_triangles(skin, submesh, submesh_index, mapping, mesh)
        _patch_vertices(model, submesh, mapping, mesh, report)
    _patch_bones(model, m2i, report)
    _patch_attachments(model, m2i, report)
    if report.moved_vertices:
        report.warnings.append(
            f"{report.moved_vertices} vertices moved; bounding box (0xA0) and "
            f"collision volumes are now stale"
        )
    if report.rebuilt_attachments:
        report.warnings.append("attachment table rebuilt at EOF; old table bytes remain unused")
    with Path(m2_path).open("wb") as fh:
        fh.write(model.raw)
    return report
