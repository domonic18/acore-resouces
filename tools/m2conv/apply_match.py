"""m2i 顶点到 M2 原始局部顶点的匹配（apply 的拓扑校验前置步骤）。"""

from __future__ import annotations

from collections.abc import Sequence

from .m2i import M2IVertex
from .model import Vertex


class ApplyError(Exception):
    """m2i 回写 M2 失败时抛出的领域异常。"""


# 顶点签名：(量化 UV1, 量化 UV2, 骨骼索引, 权重存在位)
VertexSignature = tuple[
    tuple[float, ...],
    tuple[float, ...],
    tuple[int, ...],
    tuple[int, ...],
]


def _vertex_signature(v: Vertex | M2IVertex) -> VertexSignature:
    """Roundtrip-stable vertex identity: quantized UVs + bone indices + weight presence.

    Accepts both model.Vertex (uv1/uv2/bone_indices) and m2i.M2IVertex (tex/tex2/bones).
    """
    if isinstance(v, Vertex):
        uv1, uv2, bones, weights = v.uv1, v.uv2, v.bone_indices, v.weights
    else:
        uv1, uv2, bones, weights = v.tex, v.tex2, v.bones, v.weights
    return (
        tuple(round(x, 4) for x in uv1),
        tuple(round(x, 4) for x in uv2),
        tuple(bones),
        tuple(1 if w else 0 for w in weights),
    )


def _take_unique(mapping: dict[int, int], used: set[int], mi: int, cands: Sequence[int]) -> None:
    """若候选唯一，则将 m2i 顶点 mi 绑定到该原始局部顶点。"""
    if len(cands) == 1:
        mapping[mi] = cands[0]
        used.add(cands[0])


def _signature_index(
    orig_verts: Sequence[Vertex | M2IVertex], used: set[int]
) -> dict[VertexSignature, list[int]]:
    """按签名对未被占用的原始顶点分组，供后续匹配趟次查找。"""
    sig_index: dict[VertexSignature, list[int]] = {}
    for i, v in enumerate(orig_verts):
        if i not in used:
            sig_index.setdefault(_vertex_signature(v), []).append(i)
    return sig_index


def _nearest_match(
    orig_verts: Sequence[Vertex | M2IVertex],
    m2i_verts: Sequence[M2IVertex],
    sig_index: dict[VertexSignature, list[int]],
    mapping: dict[int, int],
    used: set[int],
) -> None:
    """第三趟匹配（pass C）：在签名分组内按最近位置一对一补配剩余顶点。"""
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


def _check_dedupe(
    submesh_index: int, mapping: dict[int, int], m2i_verts: Sequence[M2IVertex]
) -> None:
    """拒绝 Blender dedupe 将骨骼分配不同的顶点合并到同一原始顶点。"""
    # Blender dedupe must not silently overwrite differing rigs
    by_orig: dict[int, list[M2IVertex]] = {}
    for mi, oi in mapping.items():
        by_orig.setdefault(oi, []).append(m2i_verts[mi])
    for oi, mvs in by_orig.items():
        rigs = {(tuple(v.bones), tuple(1 if w else 0 for w in v.weights)) for v in mvs}
        if len(rigs) > 1:
            raise ApplyError(
                f"submesh {submesh_index}: Blender dedupe merged vertices with "
                f"different bone assignments at original vertex {oi}; refusing"
            )


def match_vertices(
    orig_verts: Sequence[Vertex | M2IVertex],
    m2i_verts: Sequence[M2IVertex],
    submesh_index: int,
) -> dict[int, int]:
    """Map each m2i vertex to one original local vertex index. Raises ApplyError."""
    n = len(orig_verts)
    if len(m2i_verts) != n:
        raise ApplyError(
            f"submesh {submesh_index}: vertex count changed "
            f"({n} -> {len(m2i_verts)}); topology edits are not supported in v1"
        )
    by_pos: dict[tuple[float, ...], list[int]] = {}
    for i, v in enumerate(orig_verts):
        by_pos.setdefault(tuple(v.pos), []).append(i)
    mapping: dict[int, int] = {}
    used: set[int] = set()

    # pass A: exact position; a signature mismatch on a positional candidate
    # means the roundtrip altered UVs or rig — leave it for later passes
    for mi, mv in enumerate(m2i_verts):
        cands = [c for c in by_pos.get(tuple(mv.pos), []) if c not in used]
        sig = _vertex_signature(mv)
        cands = [c for c in cands if _vertex_signature(orig_verts[c]) == sig]
        _take_unique(mapping, used, mi, cands)
    # pass B: unique signature among leftovers
    sig_index = _signature_index(orig_verts, used)
    for mi, mv in enumerate(m2i_verts):
        if mi in mapping:
            continue
        _take_unique(
            mapping,
            used,
            mi,
            [c for c in sig_index.get(_vertex_signature(mv), []) if c not in used],
        )
    # pass C: nearest position within signature group, one-to-one
    _nearest_match(orig_verts, m2i_verts, sig_index, mapping, used)
    if len(mapping) != n:
        missing = sum(1 for mi in range(len(m2i_verts)) if mi not in mapping)
        raise ApplyError(
            f"submesh {submesh_index}: {missing} vertices unmapped after "
            f"exact/signature/nearest passes; model too heavily restructured"
        )
    _check_dedupe(submesh_index, mapping, m2i_verts)
    return mapping
