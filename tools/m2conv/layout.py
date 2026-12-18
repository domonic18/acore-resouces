"""M2 v264 (WotLK 3.3.5a) binary layout constants and low-level readers.

All offsets/strides validated against the live mount corpus (612 files, 2026-12-10).
"""

from __future__ import annotations

import struct

M2_MAGIC = 0x3032444D  # 'MD20' little-endian
SKIN_MAGIC = 0x4E494B53  # 'SKIN' little-endian
M2I_MAGIC = 0x3049324D  # 'M2I0' little-endian

M2_VERSION_WOTLK = 264

# "No entry" sentinel: empty M2Array slot, unused lookup slot, track globalSeq.
NONE = 0xFFFF


# Header table fields: (count_offset, ofs_offset). All counts/offsets are u32 pairs.
class Header:
    """MD20 头部各表的 (count_offset, ofs_offset) 字段偏移；所有 count/offset 均为 u32 对。"""

    NAME = 0x08
    GLOBAL_FLAGS = 0x10
    GLOBAL_SEQUENCES = 0x14
    ANIMATIONS = 0x1C
    ANIM_LOOKUP = 0x24
    BONES = 0x2C
    KEY_BONE_LOOKUP = 0x34
    VERTICES = 0x3C
    NUM_VIEWS = 0x44
    COLORS = 0x48
    TEXTURES = 0x50
    TEXTURE_WEIGHTS = 0x58
    TEXTURE_TRANSFORMS = 0x60
    REPLACEABLE_LOOKUP = 0x68
    MATERIALS = 0x70
    BONE_LOOKUP = 0x78
    TEXTURE_LOOKUP = 0x80
    TEX_UNIT_LOOKUP = 0x88
    TRANSPARENCY_LOOKUP = 0x90
    TEXTURE_TRANSFORM_LOOKUP = 0x98
    BBOX = 0xA0
    BOUNDING_RADIUS = 0xB8
    COLLISION_BOX = 0xBC
    COLLISION_RADIUS = 0xD4
    COLOR_TRIANGLES = 0xD8
    COLOR_VERTICES = 0xE0
    COLOR_NORMALS = 0xE8
    ATTACHMENTS = 0xF0
    ATTACHMENT_LOOKUP = 0xF8
    EVENTS = 0x100
    LIGHTS = 0x108
    CAMERAS = 0x110
    CAMERA_LOOKUP = 0x118
    RIBBONS = 0x120
    PARTICLES = 0x128
    HEADER_SIZE = 0x130


# Record strides (bytes)
STRIDE_VERTEX = 48  # pos 3f + weights 4B + bone_idx 4B + normal 3f + uv1 2f + uv2 2f
STRIDE_BONE = (
    88  # key i32 + flags u32 + parent i16 + submesh u16 + crc u32 + 3x track(20B) + pivot 3f
)
STRIDE_ATTACHMENT = 40  # id u32 + bone u16 + unk u16 + pos 3f + animate_attached track 20B
STRIDE_MATERIAL = 4  # flags u16 + blending_mode u16
STRIDE_TEXTURE = 16  # type i32 + flags i32 + filename M2Array
STRIDE_ANIM = 64

# Bone record internal offsets
BONE_KEY = 0x00
BONE_FLAGS = 0x04
BONE_PARENT = 0x08
BONE_SUBMESH = 0x0A
BONE_NAME_CRC = 0x0C
BONE_TRACK_TRANSLATION = 0x10
BONE_TRACK_ROTATION = 0x24
BONE_TRACK_SCALE = 0x38
BONE_PIVOT = 0x4C

# Attachment record internal offsets
ATT_ID = 0x00
ATT_BONE = 0x04
ATT_UNKNOWN = 0x06
ATT_POS = 0x08
ATT_ANIMATE_TRACK = 0x14  # 20 bytes, copied verbatim on write-back

# Animation sequence record (64B) internal offsets
ANIM_ID = 0x00  # u16
ANIM_VARIATION = 0x02  # u16
ANIM_LENGTH = 0x04  # u32, milliseconds
ANIM_MOVING_SPEED = 0x08  # f32
ANIM_FLAGS = 0x0C  # u32

# Sequence flags: the client reads external <stem><id:04d>-<variation:02d>.anim
# when none of bits 0x10/0x20/0x100 are set.
SEQUENCE_EXTERNAL_ANIM_MASK = 0x130

# Skin file header offsets (00.skin)
SKIN_VERTICES = 0x04
SKIN_INDICES = 0x0C
SKIN_BONE_INDICES = 0x14
SKIN_SUBMESHES = 0x1C
SKIN_BATCHES = 0x24
SKIN_BONE_COUNT_MAX = 0x2C
SKIN_HEADER_SIZE = 0x30

# Submesh (M2SkinSection) is 48 bytes for v264: 10x u16 + center 3f + sortCenter 3f + sortRadius f
STRIDE_SUBMESH = 48

# Batch (M2Batch) is 24 bytes
STRIDE_BATCH = 24

# M2 track fixed part (pre-cataclysm): interp u16 + globalSeq u16 + times M2Array + values M2Array
STRIDE_TRACK = 20


def u16(data: bytes | bytearray, off: int) -> int:
    """读取 u16。"""
    return int(struct.unpack_from("<H", data, off)[0])


def i16(data: bytes | bytearray, off: int) -> int:
    """读取 i16。"""
    return int(struct.unpack_from("<h", data, off)[0])


def u32(data: bytes | bytearray, off: int) -> int:
    """读取 u32。"""
    return int(struct.unpack_from("<I", data, off)[0])


def i32(data: bytes | bytearray, off: int) -> int:
    """读取 i32。"""
    return int(struct.unpack_from("<i", data, off)[0])


def f32(data: bytes | bytearray, off: int) -> float:
    """读取 f32。"""
    return float(struct.unpack_from("<f", data, off)[0])


def f32x3(data: bytes | bytearray, off: int) -> tuple[float, float, float]:
    """读取 3 个 f32（三维向量）。"""
    x, y, z = struct.unpack_from("<3f", data, off)
    return float(x), float(y), float(z)


def arr(data: bytes | bytearray, off: int) -> tuple[int, int]:
    """Read an M2Array field: (count, offset) u32 pair."""
    return u32(data, off), u32(data, off + 4)


def sequence_record(data: bytes | bytearray, base: int) -> tuple[int, int, int, float, int]:
    """Decode one animation sequence record: (id, variation, length_ms, moving_speed, flags)."""
    return (
        u16(data, base + ANIM_ID),
        u16(data, base + ANIM_VARIATION),
        u32(data, base + ANIM_LENGTH),
        f32(data, base + ANIM_MOVING_SPEED),
        u32(data, base + ANIM_FLAGS),
    )


def is_external_sequence(flags: int) -> bool:
    """Whether the client loads the sequence's track data from an external .anim file."""
    return flags & SEQUENCE_EXTERNAL_ANIM_MASK == 0


def read_nulstr(data: bytes | bytearray, off: int, count: int) -> str:
    """Read a NUL-terminated string stored with explicit byte count."""
    raw = data[off : off + count]
    return raw.split(b"\x00", 1)[0].decode("utf-8", "replace")
