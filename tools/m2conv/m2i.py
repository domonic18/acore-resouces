"""m2i intermediate format (M2Mod) reader/writer, pinned to version 8.1.

Byte layout verified against LunNova/blender-m2i-scripts fork (both import and
export sides read/written identically). Only 8.x is supported: 4.x lacks the
second UV set, which mount models require.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from . import layout as L

M2I_VERSION_MAJOR = 8
M2I_VERSION_MINOR = 1


@dataclass
class M2IVertex:
    """m2i 顶点：位置、权重、骨骼索引、法线与两套 UV。"""

    pos: tuple[float, float, float]  # 3 f32, WoW coords
    weights: tuple[int, int, int, int]  # 4 u8
    bones: tuple[int, int, int, int]  # 4 u8
    normal: tuple[float, float, float]  # 3 f32
    tex: tuple[float, float]  # 2 f32
    tex2: tuple[float, float]  # 2 f32


@dataclass
class M2IMesh:
    """m2i 网格：材质/着色/渲染标志、4 个贴图槽与顶点、三角形列表。"""

    id: int  # u16, from Blender mesh name Mesh%04d
    description: str
    material_override: int  # s16
    shader_id: int  # s32
    blend_mode: int  # s16
    render_flags: int  # u16
    texture_types: list[int]  # 4 x s16
    texture_names: list[str]  # 4 x str
    original_mesh_index: int  # s32
    level: int  # u16, always written as 0 by the fork
    vertices: list[M2IVertex]
    triangles: list[tuple[int, int, int]]  # 3-tuples of u16 local indices


@dataclass
class M2IBone:
    """m2i 骨骼：父子关系、位置、标志与名称 CRC 的高低半部。"""

    index: int  # u16
    parent: int  # s16
    position: tuple[float, float, float]  # 3 f32, model space == M2 bone pivot
    has_data: bool
    flags: int
    submesh_id: int
    unknown0: int  # low half of bone name crc
    unknown1: int  # high half of bone name crc


@dataclass
class M2IAttachment:
    """m2i 挂点：id、父骨骼、模型空间位置与缩放。"""

    id: int  # u32
    parent: int  # s16, bone index
    position: tuple[float, float, float]  # 3 f32, model space
    scale: float  # always 1.0 from the fork


@dataclass
class M2IFile:
    """m2i 文件顶层：网格、骨骼与挂点三张表。"""

    meshes: list[M2IMesh] = field(default_factory=list)
    bones: list[M2IBone] = field(default_factory=list)
    attachments: list[M2IAttachment] = field(default_factory=list)


class _Reader:
    """m2i 顺序读取器：按小端字段格式从内存字节流依次取值。"""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0

    def _read(self, fmt: str) -> tuple[Any, ...]:
        """按 fmt 解出小端字段元组并推进读取游标。"""
        values = struct.unpack_from("<" + fmt, self.data, self.pos)
        self.pos += struct.calcsize(fmt)
        return values

    def u8(self) -> int:
        return cast(int, self._read("B")[0])

    def u16(self) -> int:
        return cast(int, self._read("H")[0])

    def s16(self) -> int:
        return cast(int, self._read("h")[0])

    def u32(self) -> int:
        return cast(int, self._read("I")[0])

    def s32(self) -> int:
        return cast(int, self._read("i")[0])

    def f32(self) -> float:
        return cast(float, self._read("f")[0])

    def f32x3(self) -> tuple[float, float, float]:
        return cast(tuple[float, float, float], self._read("3f"))

    def bytes4(self) -> tuple[int, int, int, int]:
        return cast(tuple[int, int, int, int], self._read("4B"))

    def nulstr(self) -> str:
        end = self.data.index(b"\x00", self.pos)
        s = self.data[self.pos : end].decode("utf-8", "replace")
        self.pos = end + 1
        return s


def read_m2i(path: str | Path) -> M2IFile:
    """读取 m2i 8.x 文件并解析为 M2IFile。

    Args:
        path: m2i 文件路径（str 或 Path）。

    Returns:
        解析后的 M2IFile。

    Raises:
        ValueError: 魔数不是 m2i，或版本不在 8.0-8.1 范围。
    """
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
    """m2i 顺序写出器：把小端字段累积进内存缓冲区。"""

    def __init__(self) -> None:
        self.buf: bytearray = bytearray()

    def _w(self, fmt: str, *values: object) -> None:
        """按 fmt 打包小端字段并追加到输出缓冲区。"""
        self.buf += struct.pack("<" + fmt, *values)

    def u8(self, v: int) -> None:
        self._w("B", v)

    def u16(self, v: int) -> None:
        self._w("H", v)

    def s16(self, v: int) -> None:
        self._w("h", v)

    def u32(self, v: int) -> None:
        self._w("I", v)

    def s32(self, v: int) -> None:
        self._w("i", v)

    def f32(self, v: float) -> None:
        self._w("f", v)

    def f32x3(self, v: tuple[float, float, float]) -> None:
        self._w("3f", *v)

    def nulstr(self, s: str) -> None:
        self.buf += s.encode("utf-8") + b"\x00"


def write_m2i(f: M2IFile, path: str | Path) -> None:
    """将 M2IFile 按 8.1 布局写出到 path。

    Args:
        f: 待写出的 m2i 文件对象。
        path: 输出路径（str 或 Path）。
    """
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
