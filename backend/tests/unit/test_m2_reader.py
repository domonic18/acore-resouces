"""M2 元数据读取服务单元测试。"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from app.preview.m2_reader import (
    M2Animation,
    M2Metadata,
    external_anim_filename,
    read_animations,
    read_external_anim_files,
    read_m2_metadata,
    read_skin_texture_usage,
)

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
SAMPLE_M2 = FIXTURES_DIR / "sample.m2"


def _anim_record(
    anim_id: int,
    variation: int = 0,
    *,
    length: int = 0,
    speed: float = 0.0,
    flags: int = 0,
) -> bytes:
    """构造一条 64 字节 v264 动画序列记录。"""
    return struct.pack("<HHIfI", anim_id, variation, length, speed, flags) + b"\x00" * 48


def _write_m2_v264(
    path: Path,
    textures: list[tuple[int, str]],
    animations: list[bytes] | None = None,
) -> None:
    """写出一个最小可解析的 v264 M2 文件。

    Args:
        path: 目标路径。
        textures: [(贴图类型, 文件名)] 列表。
        animations: _anim_record 构造的动画序列记录。
    """
    animations = animations or []
    name = path.stem.encode("utf-8") + b"\x00"
    anim_table_offset = 0x380
    strings_offset = max(0x400, anim_table_offset + 64 * len(animations))
    filename_offsets: list[int] = []
    filenames = b""
    for _, filename in textures:
        filename_offsets.append(strings_offset + len(filenames))
        filenames += filename.encode("utf-8") + b"\x00"

    entries = b"".join(
        struct.pack(
            "<IIII",
            tex_type,
            0,
            len(filename.encode("utf-8")) + 1,
            filename_offsets[index],
        )
        for index, (tex_type, filename) in enumerate(textures)
    )
    anim_entries = b"".join(animations)

    data = bytearray(strings_offset + len(filenames))
    data[0:4] = b"MD20"
    struct.pack_into("<I", data, 0x04, 264)
    struct.pack_into("<II", data, 0x08, len(name), 0x100)
    struct.pack_into("<II", data, 0x1C, len(animations), anim_table_offset)
    struct.pack_into("<II", data, 0x50, len(textures), 0x200)
    struct.pack_into("<II", data, 0x80, len(textures), 0x300)
    struct.pack_into(f"<{len(textures)}h", data, 0x300, *range(len(textures)))
    data[0x100 : 0x100 + len(name)] = name
    data[0x200 : 0x200 + len(entries)] = entries
    data[0x380 : 0x380 + len(anim_entries)] = anim_entries
    data[strings_offset : strings_offset + len(filenames)] = filenames
    path.write_bytes(bytes(data))


def _write_skin(path: Path, texture_lookups: list[int]) -> None:
    """写出一个最小可解析的 SKIN 文件。

    Args:
        path: 目标路径。
        texture_lookups: 每个 batch 的 textureLookup 值。
    """
    batches_offset = 0x100
    data = bytearray(batches_offset + len(texture_lookups) * 24)
    data[0:4] = b"SKIN"
    struct.pack_into("<II", data, 0x24, len(texture_lookups), batches_offset)
    for index, lookup in enumerate(texture_lookups):
        struct.pack_into("<H", data, batches_offset + index * 24 + 16, lookup)
    path.write_bytes(bytes(data))


def test_read_m2_metadata() -> None:
    metadata = read_m2_metadata(SAMPLE_M2)
    assert isinstance(metadata, M2Metadata)
    assert metadata.name
    assert metadata.file_size > 0


def test_read_missing_file() -> None:
    with pytest.raises(FileNotFoundError):
        read_m2_metadata(Path("/nonexistent/model.m2"))


def test_read_invalid_file(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.m2"
    invalid.write_bytes(b"NOT_M2_DATA")
    with pytest.raises(ValueError):
        read_m2_metadata(invalid)


def test_read_v264_metadata(tmp_path: Path) -> None:
    model = tmp_path / "demo.m2"
    _write_m2_v264(model, [(0, "demo.blp"), (11, "")])

    metadata = read_m2_metadata(model)

    assert metadata.partial is False
    assert metadata.version == 264
    assert metadata.textures_count == 2
    assert [(t.texture_type, t.filename) for t in metadata.textures] == [
        (0, "demo.blp"),
        (11, ""),
    ]
    assert metadata.texture_lookups == [0, 1]


def test_read_skin_texture_usage(tmp_path: Path) -> None:
    model = tmp_path / "demo.m2"
    _write_m2_v264(model, [(0, "a.blp"), (0, "b.blp"), (0, "c.blp")])
    _write_skin(tmp_path / "demo.skin", [0, 2])

    metadata = read_m2_metadata(model)
    used = read_skin_texture_usage(model, metadata)

    assert used == {0, 2}


def test_read_skin_texture_usage_empty_without_lookups(tmp_path: Path) -> None:
    model = tmp_path / "demo.m2"
    _write_m2_v264(model, [(0, "a.blp")])
    metadata = read_m2_metadata(model)
    metadata.texture_lookups = []

    assert read_skin_texture_usage(model, metadata) == set()


def test_read_animations_decodes_v264_record(tmp_path: Path) -> None:
    model = tmp_path / "demo.m2"
    record = _anim_record(5, 2, length=1234, speed=1.5, flags=0x20)
    _write_m2_v264(model, [], [record])

    animations = read_animations(model.read_bytes())

    assert animations == [
        M2Animation(anim_id=5, variation=2, length=1234, moving_speed=1.5, flags=0x20)
    ]
    assert not animations[0].external


def test_external_anim_flag_criterion() -> None:
    """flags 与 0x130 相与为 0 才是外置 .anim，其余位不影响判定。"""
    assert M2Animation(0, 0, 0, 0.0, 0).external
    assert M2Animation(0, 0, 0, 0.0, 0x20).external is False
    assert M2Animation(0, 0, 0, 0.0, 0x10).external is False
    assert M2Animation(0, 0, 0, 0.0, 0x100).external is False


def test_external_anim_filename_formats_id_and_variation() -> None:
    animation = M2Animation(anim_id=5, variation=3, length=0, moving_speed=0.0, flags=0)

    assert external_anim_filename("Demo", animation) == "Demo0005-03.anim"


def test_read_external_anim_files_filters_embedded(tmp_path: Path) -> None:
    model = tmp_path / "demo.m2"
    _write_m2_v264(
        model,
        [],
        [
            _anim_record(5, 3),
            _anim_record(7, flags=0x20),
        ],
    )

    assert read_external_anim_files(model) == ["demo0005-03.anim"]
