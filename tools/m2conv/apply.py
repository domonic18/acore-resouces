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

import struct
from dataclasses import dataclass, field
from pathlib import Path

from . import layout as L
from .m2i import read_m2i
from .model import read_m2

POS_EPSILON = 1e-5


class ApplyError(Exception):
    pass


@dataclass
class ApplyReport:
    patched_vertices: int = 0
    moved_vertices: int = 0
    patched_bones: int = 0
    moved_bones: int = 0
    patched_attachments: int = 0
    rebuilt_attachments: bool = False
    warnings: list = field(default_factory=list)


def _vertex_signature(v):
    """Roundtrip-stable vertex identity: quantized UVs + bone indices + weight presence.

    Accepts both model.Vertex (uv1/uv2/bone_indices) and m2i.M2IVertex (tex/tex2/bones).
    """
    if hasattr(v, "uv1"):
        uv1, uv2, bones, weights = v.uv1, v.uv2, v.bone_indices, v.weights
    else:
        uv1, uv2, bones, weights = v.tex, v.tex2, v.bones, v.weights
    return (
        tuple(round(x, 4) for x in uv1),
        tuple(round(x, 4) for x in uv2),
        tuple(bones),
        tuple(1 if w else 0 for w in weights),
    )


def _match_vertices(orig_verts, m2i_verts, submesh_index):
    """Map each m2i vertex to one original local vertex index. Raises ApplyError."""
    n = len(orig_verts)
    if len(m2i_verts) != n:
        raise ApplyError(
            f"submesh {submesh_index}: vertex count changed "
            f"({n} -> {len(m2i_verts)}); topology edits are not supported in v1"
        )
    by_pos: dict[tuple[float, float, float], list[int]] = {}
    for i, v in enumerate(orig_verts):
        by_pos.setdefault(tuple(v.pos), []).append(i)
    mapping = {}
    used = set()

    def take(mi, cands):
        if len(cands) == 1:
            mapping[mi] = cands[0]
            used.add(cands[0])
            return True
        return False

    # pass A: exact position; a signature mismatch on a positional candidate
    # means the roundtrip altered UVs or rig — leave it for later passes
    for mi, mv in enumerate(m2i_verts):
        cands = [c for c in by_pos.get(tuple(mv.pos), []) if c not in used]
        sig = _vertex_signature(mv)
        cands = [c for c in cands if _vertex_signature(orig_verts[c]) == sig]
        take(mi, cands)
    # pass B: unique signature among leftovers
    sig_index: dict[tuple[object, ...], list[int]] = {}
    for i, v in enumerate(orig_verts):
        if i not in used:
            sig_index.setdefault(_vertex_signature(v), []).append(i)
    for mi, mv in enumerate(m2i_verts):
        if mi in mapping:
            continue
        take(mi, [c for c in sig_index.get(_vertex_signature(mv), []) if c not in used])
    # pass C: nearest position within signature group, one-to-one
    for mi, mv in enumerate(m2i_verts):
        if mi in mapping:
            continue
        sig = _vertex_signature(mv)
        cands = [c for c in sig_index.get(sig, []) if c not in used]
        if cands:
            best = min(
                cands, key=lambda c: sum((a - b) ** 2 for a, b in zip(orig_verts[c].pos, mv.pos))
            )
            mapping[mi] = best
            used.add(best)
    if len(mapping) != n:
        missing = sum(1 for mi in range(len(m2i_verts)) if mi not in mapping)
        raise ApplyError(
            f"submesh {submesh_index}: {missing} vertices unmapped after "
            f"exact/signature/nearest passes; model too heavily restructured"
        )
    # Blender dedupe must not silently overwrite differing rigs
    by_orig: dict[int, list] = {}
    for mi, oi in mapping.items():
        by_orig.setdefault(oi, []).append(m2i_verts[mi])
    for oi, mvs in by_orig.items():
        rigs = {(tuple(v.bones), tuple(1 if w else 0 for w in v.weights)) for v in mvs}
        if len(rigs) > 1:
            raise ApplyError(
                f"submesh {submesh_index}: Blender dedupe merged vertices with "
                f"different bone assignments at original vertex {oi}; refusing"
            )
    return mapping


def _check_triangles(skin, submesh, submesh_index, mapping, m2i_mesh):
    """Mapped triangle multiset must equal the original local triangle multiset.

    skin.indices hold GLOBAL skin-vertex indices; the local form subtracts
    the submesh vertex_start (validated corpus-wide, 612 files).
    """
    orig = set()
    for k in range(submesh.index_start, submesh.index_start + submesh.index_count, 3):
        orig.add(tuple(sorted(i - submesh.vertex_start for i in skin.indices[k : k + 3])))
    mapped = set()
    for tri in m2i_mesh.triangles:
        mapped.add(tuple(sorted(mapping[t] for t in tri)))
    if orig != mapped:
        raise ApplyError(
            f"submesh {submesh_index}: triangle set changed after roundtrip "
            f"({len(orig)} vs {len(mapped)} unique); topology edits are not supported in v1"
        )


def _rig_changed(orig_weights, orig_bones, new_weights, new_bones):
    """True unless the change is pure weight-renormalization noise.

    The fork exporter recomputes weights as int(w/sum*255) then tops up to
    255, so an untouched vertex drifts by ±1 per component with equal sum.
    """
    if tuple(orig_bones) != tuple(new_bones):
        return True
    if sum(orig_weights) != sum(new_weights):
        return True
    return any(abs(a - b) > 1 for a, b in zip(orig_weights, new_weights))


def _patch_vertices(model, submesh, mapping, m2i_mesh, report):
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


def _patch_bones(model, m2i, report):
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


def _patch_attachments(model, m2i, report):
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


def _attachment_ofs(model, record_index):
    _, ofs = L.arr(model.raw, L.Header.ATTACHMENTS)
    return ofs + record_index * L.STRIDE_ATTACHMENT


def _rebuild_attachments(model, attachments, report):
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


def apply_m2i(m2_path, m2i_path):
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
        mapping = _match_vertices(orig_verts, mesh.vertices, submesh_index)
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
