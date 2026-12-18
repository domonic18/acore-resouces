"""m2i intermediate format (M2Mod) reader/writer, pinned to version 8.1.

Byte layout verified against LunNova/blender-m2i-scripts fork (both import and
export sides read/written identically). Only 8.x is supported: 4.x lacks the
second UV set, which mount models require.
"""

from dataclasses import dataclass, field
from pathlib import Path

from . import layout as L

M2I_VERSION_MAJOR = 8
M2I_VERSION_MINOR = 1


@dataclass
class M2IVertex:
    pos: tuple  # 3 f32, WoW coords
    weights: tuple  # 4 u8
    bones: tuple  # 4 u8
    normal: tuple  # 3 f32
    tex: tuple  # 2 f32
    tex2: tuple  # 2 f32


@dataclass
class M2IMesh:
    id: int  # u16, from Blender mesh name Mesh%04d
    description: str
    material_override: int  # s16
    shader_id: int  # s32
    blend_mode: int  # s16
    render_flags: int  # u16
    texture_types: list  # 4 x s16
    texture_names: list  # 4 x str
    original_mesh_index: int  # s32
    level: int  # u16, always written as 0 by the fork
    vertices: list
    triangles: list  # 3-tuples of u16 local indices


@dataclass
class M2IBone:
    index: int  # u16
    parent: int  # s16
    position: tuple  # 3 f32, model space == M2 bone pivot
    has_data: bool
    flags: int
    submesh_id: int
    unknown0: int  # low half of bone name crc
    unknown1: int  # high half of bone name crc


@dataclass
class M2IAttachment:
    id: int  # u32
    parent: int  # s16, bone index
    position: tuple  # 3 f32, model space
    scale: float  # always 1.0 from the fork


@dataclass
class M2IFile:
    meshes: list = field(default_factory=list)
    bones: list = field(default_factory=list)
    attachments: list = field(default_factory=list)


class _Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def _read(self, fmt):
        import struct

        values = struct.unpack_from("<" + fmt, self.data, self.pos)
        self.pos += struct.calcsize(fmt)
        return values

    def u8(self):
        return self._read("B")[0]

    def u16(self):
        return self._read("H")[0]

    def s16(self):
        return self._read("h")[0]

    def u32(self):
        return self._read("I")[0]

    def s32(self):
        return self._read("i")[0]

    def f32(self):
        return self._read("f")[0]

    def f32x3(self):
        return self._read("3f")

    def bytes4(self):
        return self._read("4B")

    def nulstr(self):
        end = self.data.index(b"\x00", self.pos)
        s = self.data[self.pos : end].decode("utf-8", "replace")
        self.pos = end + 1
        return s


def read_m2i(path):
    with Path(path).open("rb") as fh:
        data = fh.read()
    r = _Reader(data)
    if r.u32() != L.M2I_MAGIC:
        raise ValueError(f"{path}: not an m2i file")
    major, minor = r.u16(), r.u16()
    if not (8, 0) <= (major, minor) <= (8, 1):
        raise ValueError(f"{path}: unsupported m2i version {major}.{minor} (need 8.0-8.1)")
    f = M2IFile()
    for _ in range(r.u32()):  # meshes
        m = M2IMesh(
            id=r.u16(),
            description=r.nulstr(),
            material_override=r.s16(),
            shader_id=r.s32(),
            blend_mode=r.s16(),
            render_flags=r.u16(),
            texture_types=[],
            texture_names=[],
            original_mesh_index=0,
            level=0,
            vertices=[],
            triangles=[],
        )
        for _ in range(4):
            m.texture_types.append(r.s16())
            m.texture_names.append(r.nulstr())
        m.original_mesh_index = r.s32()
        m.level = r.u16()
        for _ in range(r.u32()):  # vertices
            m.vertices.append(
                M2IVertex(
                    pos=r.f32x3(),
                    weights=r.bytes4(),
                    bones=r.bytes4(),
                    normal=r.f32x3(),
                    tex=(r.f32(), r.f32()),
                    tex2=(r.f32(), r.f32()),
                )
            )
        for _ in range(r.u32()):  # triangles
            m.triangles.append((r.u16(), r.u16(), r.u16()))
        f.meshes.append(m)
    for _ in range(r.u32()):  # bones
        f.bones.append(
            M2IBone(
                index=r.u16(),
                parent=r.s16(),
                position=r.f32x3(),
                has_data=bool(r.u8()),
                flags=r.u32(),
                submesh_id=r.u16(),
                unknown0=r.u16(),
                unknown1=r.u16(),
            )
        )
    for _ in range(r.u32()):  # attachments
        f.attachments.append(
            M2IAttachment(
                id=r.u32(),
                parent=r.s16(),
                position=r.f32x3(),
                scale=r.f32(),
            )
        )
    return f


class _Writer:
    def __init__(self):
        import struct

        self._struct = struct
        self.buf = bytearray()

    def _w(self, fmt, *values):
        self.buf += self._struct.pack("<" + fmt, *values)

    def u8(self, v):
        self._w("B", v)

    def u16(self, v):
        self._w("H", v)

    def s16(self, v):
        self._w("h", v)

    def u32(self, v):
        self._w("I", v)

    def s32(self, v):
        self._w("i", v)

    def f32(self, v):
        self._w("f", v)

    def f32x3(self, v):
        self._w("3f", *v)

    def nulstr(self, s):
        self.buf += s.encode("utf-8") + b"\x00"


def write_m2i(f, path):
    w = _Writer()
    w.u32(L.M2I_MAGIC)
    w.u16(M2I_VERSION_MAJOR)
    w.u16(M2I_VERSION_MINOR)
    w.u32(len(f.meshes))
    for m in f.meshes:
        w.u16(m.id)
        w.nulstr(m.description)
        w.s16(m.material_override)
        w.s32(m.shader_id)
        w.s16(m.blend_mode)
        w.u16(m.render_flags)
        for i in range(4):
            w.s16(m.texture_types[i])
            w.nulstr(m.texture_names[i])
        w.s32(m.original_mesh_index)
        w.u16(m.level)
        w.u32(len(m.vertices))
        for v in m.vertices:
            w.f32x3(v.pos)
            for x in v.weights:
                w.u8(x)
            for x in v.bones:
                w.u8(x)
            w.f32x3(v.normal)
            w.f32(v.tex[0])
            w.f32(v.tex[1])
            w.f32(v.tex2[0])
            w.f32(v.tex2[1])
        w.u32(len(m.triangles))
        for t in m.triangles:
            w.u16(t[0])
            w.u16(t[1])
            w.u16(t[2])
    w.u32(len(f.bones))
    for b in f.bones:
        w.u16(b.index)
        w.s16(b.parent)
        w.f32x3(b.position)
        w.u8(1 if b.has_data else 0)
        w.u32(b.flags)
        w.u16(b.submesh_id)
        w.u16(b.unknown0)
        w.u16(b.unknown1)
    w.u32(len(f.attachments))
    for a in f.attachments:
        w.u32(a.id)
        w.s16(a.parent)
        w.f32x3(a.position)
        w.f32(a.scale)
    w.u32(0)  # camera count, empty
    with Path(path).open("wb") as fh:
        fh.write(bytes(w.buf))
