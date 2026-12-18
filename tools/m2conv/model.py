"""Parsed M2 v264 model + 00.skin profile, with byte-accurate raw access for in-place patching."""

import struct
from dataclasses import dataclass
from pathlib import Path

from . import layout as L


@dataclass
class Vertex:
    pos: tuple  # 3 floats, WoW coords (x=forward, y=left, z=up)
    weights: tuple  # 4 x u8
    bone_indices: tuple  # 4 x u8, indices into global bone table
    normal: tuple  # 3 floats
    uv1: tuple  # 2 floats
    uv2: tuple  # 2 floats


@dataclass
class Bone:
    index: int
    parent: int
    flags: int
    submesh_id: int
    name_crc: int
    pivot: tuple  # 3 floats, model space
    has_translation: bool
    has_rotation: bool
    has_scale: bool


@dataclass
class Attachment:
    record_index: int
    id: int
    bone: int
    unknown: int
    pos: tuple  # 3 floats, model space, relative to bone pivot basis
    animate_track_raw: bytes  # 20 bytes, preserved verbatim


@dataclass
class Material:
    flags: int
    blending_mode: int


@dataclass
class Texture:
    type: int
    flags: int
    name: str


@dataclass
class Submesh:
    skin_section_id: int
    level: int
    vertex_start: int
    vertex_count: int
    index_start: int
    index_count: int
    bone_count: int
    bone_combo_index: int
    bone_influences: int
    center_bone_index: int
    center_pos: tuple


@dataclass
class Batch:
    flags: int
    priority_plane: int
    shader_id: int
    skin_section_index: int
    geoset_index: int
    color_index: int
    material_index: int
    material_layer: int
    texture_count: int
    texture_combo_index: int
    texture_coord_combo_index: int
    texture_weight_combo_index: int
    texture_transform_combo_index: int


@dataclass
class Skin:
    vertices: list  # global vertex indices, u16
    indices: list  # local triangle indices, u16
    submeshes: list
    batches: list
    bone_count_max: int


@dataclass
class M2Model:
    path: Path
    raw: bytearray
    version: int
    name: str
    global_flags: int
    bones: list
    attachments: list
    vertices: list
    materials: list
    textures: list
    texture_lookup: list
    tex_unit_lookup: list
    skin: Skin

    @property
    def bones_ofs(self):
        return L.u32(self.raw, L.Header.BONES + 4)

    @property
    def vertices_ofs(self):
        return L.u32(self.raw, L.Header.VERTICES + 4)

    @property
    def attachments_count(self):
        return L.u32(self.raw, L.Header.ATTACHMENTS)


def _read_track_has_data(raw, bone_off, track_off):
    n_times = L.u32(raw, bone_off + track_off + 4)
    return n_times > 0


def _parse_bones(raw, count, ofs):
    bones = []
    for i in range(count):
        b = ofs + i * L.STRIDE_BONE
        bones.append(
            Bone(
                index=i,
                parent=L.i16(raw, b + L.BONE_PARENT),
                flags=L.u32(raw, b + L.BONE_FLAGS),
                submesh_id=L.u16(raw, b + L.BONE_SUBMESH),
                name_crc=L.u32(raw, b + L.BONE_NAME_CRC),
                pivot=L.f32x3(raw, b + L.BONE_PIVOT),
                has_translation=_read_track_has_data(raw, b, L.BONE_TRACK_TRANSLATION),
                has_rotation=_read_track_has_data(raw, b, L.BONE_TRACK_ROTATION),
                has_scale=_read_track_has_data(raw, b, L.BONE_TRACK_SCALE),
            )
        )
    return bones


def _parse_attachments(raw, count, ofs):
    attachments = []
    for i in range(count):
        a = ofs + i * L.STRIDE_ATTACHMENT
        attachments.append(
            Attachment(
                record_index=i,
                id=L.u32(raw, a + L.ATT_ID),
                bone=L.u16(raw, a + L.ATT_BONE),
                unknown=L.u16(raw, a + L.ATT_UNKNOWN),
                pos=L.f32x3(raw, a + L.ATT_POS),
                animate_track_raw=bytes(raw[a + L.ATT_ANIMATE_TRACK : a + L.STRIDE_ATTACHMENT]),
            )
        )
    return attachments


def _parse_vertices(raw, count, ofs):
    vertices = []
    for i in range(count):
        v = ofs + i * L.STRIDE_VERTEX
        vertices.append(
            Vertex(
                pos=L.f32x3(raw, v),
                weights=struct.unpack_from("<4B", raw, v + 12),
                bone_indices=struct.unpack_from("<4B", raw, v + 16),
                normal=L.f32x3(raw, v + 20),
                uv1=struct.unpack_from("<2f", raw, v + 32),
                uv2=struct.unpack_from("<2f", raw, v + 40),
            )
        )
    return vertices


def _parse_materials(raw, count, ofs):
    return [Material(L.u16(raw, ofs + i * 4), L.u16(raw, ofs + i * 4 + 2)) for i in range(count)]


def _parse_textures(raw, count, ofs):
    textures = []
    for i in range(count):
        t = ofs + i * L.STRIDE_TEXTURE
        n, o = L.arr(raw, t + 8)
        textures.append(
            Texture(
                type=L.i32(raw, t),
                flags=L.i32(raw, t + 4),
                name=L.read_nulstr(raw, o, n) if n else "",
            )
        )
    return textures


def _parse_submeshes(skin_raw, count, ofs):
    out = []
    for i in range(count):
        s = ofs + i * L.STRIDE_SUBMESH
        u16s = struct.unpack_from("<10H", skin_raw, s)
        out.append(
            Submesh(
                skin_section_id=u16s[0],
                level=u16s[1],
                vertex_start=u16s[2],
                vertex_count=u16s[3],
                index_start=u16s[4],
                index_count=u16s[5],
                bone_count=u16s[6],
                bone_combo_index=u16s[7],
                bone_influences=u16s[8],
                center_bone_index=u16s[9],
                center_pos=L.f32x3(skin_raw, s + 20),
            )
        )
    return out


def _parse_batches(skin_raw, count, ofs):
    out = []
    for i in range(count):
        s = ofs + i * L.STRIDE_BATCH
        f = struct.unpack_from("<12H", skin_raw, s)
        out.append(
            Batch(
                flags=f[0] & 0xFF,
                priority_plane=f[0] >> 8 if f[0] >> 8 < 128 else (f[0] >> 8) - 256,
                shader_id=f[1],
                skin_section_index=f[2],
                geoset_index=f[3],
                color_index=f[4],
                material_index=f[5],
                material_layer=f[6],
                texture_count=f[7],
                texture_combo_index=f[8],
                texture_coord_combo_index=f[9],
                texture_weight_combo_index=f[10],
                texture_transform_combo_index=f[11],
            )
        )
    return out


def parse_skin(raw):
    if L.u32(raw, 0) != L.SKIN_MAGIC:
        raise ValueError("not a SKIN file")
    n_v, o_v = L.arr(raw, L.SKIN_VERTICES)
    n_i, o_i = L.arr(raw, L.SKIN_INDICES)
    n_sub, o_sub = L.arr(raw, L.SKIN_SUBMESHES)
    n_bat, o_bat = L.arr(raw, L.SKIN_BATCHES)
    verts = [L.u16(raw, o_v + 2 * i) for i in range(n_v)]
    indices = [L.u16(raw, o_i + 2 * i) for i in range(n_i)]
    return Skin(
        vertices=verts,
        indices=indices,
        submeshes=_parse_submeshes(raw, n_sub, o_sub),
        batches=_parse_batches(raw, n_bat, o_bat),
        bone_count_max=L.u32(raw, L.SKIN_BONE_COUNT_MAX),
    )


def load_skin_for(m2_path):
    stem = Path(m2_path).stem
    skin_path = Path(m2_path).with_name(f"{stem}00.skin")
    if not skin_path.exists():
        raise FileNotFoundError(f"missing skin profile: {skin_path}")
    with skin_path.open("rb") as fh:
        return skin_path, parse_skin(fh.read())


def read_m2(path):
    with Path(path).open("rb") as fh:
        raw = bytearray(fh.read())
    if L.u32(raw, 0) != L.M2_MAGIC:
        raise ValueError(f"{path}: not an M2 file")
    version = L.u32(raw, 4)
    if version != L.M2_VERSION_WOTLK:
        raise ValueError(f"{path}: unsupported M2 version {version} (need 264)")
    name_n, name_ofs = L.arr(raw, L.Header.NAME)
    name = L.read_nulstr(raw, name_ofs, name_n) if name_n else ""
    nbones, obones = L.arr(raw, L.Header.BONES)
    natt, oatt = L.arr(raw, L.Header.ATTACHMENTS)
    nverts, overt = L.arr(raw, L.Header.VERTICES)
    nmat, omat = L.arr(raw, L.Header.MATERIALS)
    ntex, otex = L.arr(raw, L.Header.TEXTURES)
    ntl, otl = L.arr(raw, L.Header.TEXTURE_LOOKUP)
    ntu, otu = L.arr(raw, L.Header.TEX_UNIT_LOOKUP)
    _, skin = load_skin_for(path)
    return M2Model(
        path=Path(path),
        raw=raw,
        version=version,
        name=name,
        global_flags=L.u32(raw, L.Header.GLOBAL_FLAGS),
        bones=_parse_bones(raw, nbones, obones),
        attachments=_parse_attachments(raw, natt, oatt),
        vertices=_parse_vertices(raw, nverts, overt),
        materials=_parse_materials(raw, nmat, omat),
        textures=_parse_textures(raw, ntex, otex),
        texture_lookup=[L.u16(raw, otl + 2 * i) for i in range(ntl)],
        tex_unit_lookup=[L.u16(raw, otu + 2 * i) for i in range(ntu)],
        skin=skin,
    )
