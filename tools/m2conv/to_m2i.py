"""M2 v264 model + 00.skin -> m2i 8.1 (M2Mod intermediate) conversion.

One m2i mesh per skin submesh; OriginalMeshIndex carries the submesh index
back through Blender. Geometry stays in WoW model space (no transform here —
the Blender leg does the axis swap). Values the fork importer cannot hold in
its Blender enums (legacy shader ids 0-19) are neutralized to -1: apply never
writes materials back, so this loses nothing.
"""

from .m2i import (
    M2IAttachment,
    M2IBone,
    M2IFile,
    M2IMesh,
    M2IVertex,
    write_m2i,
)

RENDER_FLAGS_REPRESENTABLE = 0x1 | 0x2 | 0x4 | 0x8 | 0x10 | 0x40 | 0x80 | 0x400 | 0x800
SHADER_ID_MIN = 32768
SHADER_ID_MAX = 32801


def _mesh_properties(model, submesh_index):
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
    truncated = False
    for j in range(4):
        combo = batch.texture_combo_index + j
        if j < batch.texture_count and combo < len(model.texture_lookup):
            tex = model.textures[model.texture_lookup[combo]]
            texture_types.append(tex.type)
            texture_names.append(tex.name)
        else:
            texture_types.append(-1)
            texture_names.append("")
    if batch.texture_count > 4:
        truncated = batch.texture_count
    return shader_id, blend_mode, render_flags, texture_types, texture_names, truncated


def _mesh_from_submesh(model, submesh, submesh_index):
    skin = model.skin
    shader_id, blend_mode, render_flags, texture_types, texture_names, truncated = _mesh_properties(
        model, submesh_index
    )
    verts = []
    for k in range(submesh.vertex_start, submesh.vertex_start + submesh.vertex_count):
        v = model.vertices[skin.vertices[k]]
        verts.append(
            M2IVertex(
                pos=tuple(v.pos),
                weights=tuple(v.weights),
                bones=tuple(v.bone_indices),
                normal=tuple(v.normal),
                tex=tuple(v.uv1),
                tex2=tuple(v.uv2),
            )
        )
    # skin triangle indices are GLOBAL skin-vertex indices (validated 612
    # files / 2777 submeshes); m2i wants per-mesh local indices
    tris = [
        tuple(i - submesh.vertex_start for i in skin.indices[k : k + 3])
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


def convert(model):
    """Build an M2IFile from a parsed M2Model. Returns (M2IFile, warnings list)."""
    warnings = []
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
                position=tuple(b.pivot),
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
                position=tuple(a.pos),
                scale=1.0,
            )
        )
    return f, warnings


def m2_to_m2i(m2_path, m2i_path):
    """Read an M2 (+00.skin) and write its m2i 8.1 counterpart. Returns warnings."""
    from .model import read_m2

    model = read_m2(m2_path)
    f, warnings = convert(model)
    write_m2i(f, m2i_path)
    return f, warnings
