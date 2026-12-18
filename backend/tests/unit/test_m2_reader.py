"""M2 元数据读取服务单元测试。"""

from __future__ import annotations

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
from tests.factories import make_anim_record, write_m2, write_skin

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
SAMPLE_M2 = FIXTURES_DIR / "sample.m2"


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
    write_m2(model, [(0, "demo.blp"), (11, "")])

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
    write_m2(model, [(0, "a.blp"), (0, "b.blp"), (0, "c.blp")])
    write_skin(tmp_path / "demo.skin", [0, 2])

    metadata = read_m2_metadata(model)
    used = read_skin_texture_usage(model, metadata)

    assert used == {0, 2}


def test_read_skin_texture_usage_empty_without_lookups(tmp_path: Path) -> None:
    model = tmp_path / "demo.m2"
    write_m2(model, [(0, "a.blp")])
    metadata = read_m2_metadata(model)
    metadata.texture_lookups = []

    assert read_skin_texture_usage(model, metadata) == set()


def test_read_animations_decodes_v264_record(tmp_path: Path) -> None:
    model = tmp_path / "demo.m2"
    record = make_anim_record(5, 2, length=1234, speed=1.5, flags=0x20)
    write_m2(model, [], [record])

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
    write_m2(
        model,
        [],
        [
            make_anim_record(5, 3),
            make_anim_record(7, flags=0x20),
        ],
    )

    assert read_external_anim_files(model) == ["demo0005-03.anim"]
