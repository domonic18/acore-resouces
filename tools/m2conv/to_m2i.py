"""M2 v264 model + 00.skin -> m2i 8.1 (M2Mod intermediate) conversion.

One m2i mesh per skin submesh; OriginalMeshIndex carries the submesh index
back through Blender. Geometry stays in WoW model space (no transform here —
the Blender leg does the axis swap). Values the fork importer cannot hold in
its Blender enums (legacy shader ids 0-19) are neutralized to -1: apply never
writes materials back, so this loses nothing.
"""

from __future__ import annotations

from pathlib import Path
from typing import cast

from .m2i import (
    M2IAttachment,
    M2IBone,
    M2IFile,
    M2IMesh,
    M2IVertex,
    write_m2i,
)
from .model import M2Model, Submesh, read_m2

RENDER_FLAGS_REPRESENTABLE = 0x1 | 0x2 | 0x4 | 0x8 | 0x10 | 0x40 | 0x80 | 0x400 | 0x800
SHADER_ID_MIN = 32768
SHADER_ID_MAX = 32801
MAX_M2I_TEXTURE_SLOTS = 4  # m2i 固定 4 个贴图槽


def _mesh_properties(
    model: M2Model, submesh_index: int
) -> tuple[int, int, int, list[int], list[str], int | bool]:
    """从子网格对应的 batch/material 推导着色器、混合模式、渲染标志与贴图槽。"""
    skin = model.skin
    batch = next((b for b in skin.batches if b.skin_section_index == submesh_index), None)
    if batch is None:
        return -1, -1, 0, [-1] * 4, [""] * 4, 0
    shader_id = batch.shader_id if SHADER_ID_MIN <= batch.shader_id <= SHADER_ID_MAX else -1
    material = (
        model.materials[batch.material_index]
        if batch.material_index < len(model.materials)
        else None
    )
    blend_mode = material.blending_mode if material else -1
    render_flags = (material.flags if material else 0) & RENDER_FLAGS_REPRESENTABLE
    texture_types = []
    texture_names = []
    truncated: int | bool = False
    for j in range(4):
        combo = batch.texture_combo_index + j
        if j < batch.texture_count and combo < len(model.texture_lookup):
            tex = model.textures[model.texture_lookup[combo]]
            texture_types.append(tex.type)
            texture_names.append(tex.name)
        else:
            texture_types.append(-1)
            texture_names.append("")
    if batch.texture_count > MAX_M2I_TEXTURE_SLOTS:
        truncated = batch.texture_count
    return shader_id, blend_mode, render_flags, texture_types, texture_names, truncated


def _mesh_from_submesh(
    model: M2Model, submesh: Submesh, submesh_index: int
) -> tuple[M2IMesh, int | bool]:
    """构建单个子网格对应的 M2IMesh 并返回其贴图截断标记。"""
    skin = model.skin
    shader_id, blend_mode, render_flags, texture_types, texture_names, truncated = _mesh_properties(
        model, submesh_index
    )
    verts = []
    for k in range(submesh.vertex_start, submesh.vertex_start + submesh.vertex_count):
        v = model.vertices[skin.vertices[k]]
        verts.append(
            M2IVertex(
                pos=cast("tuple[float, float, float]", tuple(v.pos)),
                weights=cast("tuple[int, int, int, int]", tuple(v.weights)),
                bones=cast("tuple[int, int, int, int]", tuple(v.bone_indices)),
                normal=cast("tuple[float, float, float]", tuple(v.normal)),
                tex=cast("tuple[float, float]", tuple(v.uv1)),
                tex2=cast("tuple[float, float]", tuple(v.uv2)),
            )
        )
    # skin triangle indices are GLOBAL skin-vertex indices (validated 612
    # files / 2777 submeshes); m2i wants per-mesh local indices
    start = submesh.vertex_start
    tris = [
        (
            skin.indices[k] - start,
            skin.indices[k + 1] - start,
            skin.indices[k + 2] - start,
        )
        for k in range(submesh.index_start, submesh.index_start + submesh.index_count, 3)
    ]
    mesh = M2IMesh(
        id=submesh_index,
        description=f"sub{submesh.skin_section_id}_lvl{submesh.level}",
        material_override=-1,
        shader_id=shader_id,
        blend_mode=blend_mode,
        render_flags=render_flags,
        texture_types=texture_types,
        texture_names=texture_names,
        original_mesh_index=submesh_index,
        level=0,
        vertices=verts,
        triangles=tris,
    )
    return mesh, truncated


def convert(model: M2Model) -> tuple[M2IFile, list[str]]:
    """Build an M2IFile from a parsed M2Model. Returns (M2IFile, warnings list)."""
    warnings: list[str] = []
    f = M2IFile()
    for i, submesh in enumerate(model.skin.submeshes):
        mesh, truncated = _mesh_from_submesh(model, submesh, i)
        f.meshes.append(mesh)
        if truncated:
            warnings.append(
                f"submesh {i}: batch texture_count={truncated} >4, textures truncated to 4 slots"
            )
    for b in model.bones:
        crc = b.name_crc & 0xFFFFFFFF
        f.bones.append(
            M2IBone(
                index=b.index,
                parent=b.parent,
                position=cast("tuple[float, float, float]", tuple(b.pivot)),
                has_data=b.has_translation or b.has_rotation or b.has_scale,
                flags=b.flags,
                submesh_id=b.submesh_id,
                unknown0=crc & 0xFFFF,
                unknown1=(crc >> 16) & 0xFFFF,
            )
        )
    for a in model.attachments:
        f.attachments.append(
            M2IAttachment(
                id=a.id,
                parent=a.bone,
                position=cast("tuple[float, float, float]", tuple(a.pos)),
                scale=1.0,
            )
        )
    return f, warnings


def m2_to_m2i(m2_path: str | Path, m2i_path: str | Path) -> tuple[M2IFile, list[str]]:
    """Read an M2 (+00.skin) and write its m2i 8.1 counterpart. Returns warnings."""
    model = read_m2(m2_path)
    f, warnings = convert(model)
    write_m2i(f, m2i_path)
    return f, warnings
