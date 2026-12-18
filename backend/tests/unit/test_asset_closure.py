"""资源依赖闭包单元测试。

闭包决定补丁发哪些客户端文件：发少了 → 白模/读不到动画；发多了 → 覆盖
客户端官方档案里的同名资源（坐骑 0323 曾连带替换掉官方原龙的四套模型）。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import settings
from app.resources.asset_closure import compute_closure
from app.schemas.dbc import CreatureDisplayInfo, CreatureModelData
from app.schemas.resource import DbcInfo, Mount, OfficialDbInfo
from tests.factories import make_anim_record, make_mount, write_m2, write_skin


def _make_mount(
    model_folder: str,
    model_name: str,
    variations: list[str | None] | None = None,
) -> Mount:
    """构造一个只带模型声明的坐骑对象。"""
    slots = variations or [None, None, None]
    return make_mount(
        99901,
        model_folder=model_folder,
        official_db=OfficialDbInfo(name="测试坐骑"),
        dbc=DbcInfo(
            creature_model_data=CreatureModelData(id=104999, model_name=model_name),
            creature_display_info=CreatureDisplayInfo(
                id=140999,
                model_id=104999,
                texture_variation_1=slots[0],
                texture_variation_2=slots[1],
                texture_variation_3=slots[2],
            ),
        ),
    )


@pytest.fixture
def sources(tmp_path: Path):
    """把素材根目录指到临时目录。"""
    original = settings.sources_dir
    settings.sources_dir = tmp_path
    try:
        yield tmp_path
    finally:
        settings.sources_dir = original


def _make_model_dir(sources: Path, model_folder: str) -> Path:
    """建出 sources/mounts/<model_folder>/<子目录>/ 目录。"""
    directory = sources / "mounts" / model_folder / "Sub"
    directory.mkdir(parents=True)
    return directory


def test_closure_only_includes_referenced_files(sources: Path) -> None:
    """只发客户端会读的文件：模型、两个皮肤、被引用的贴图。"""
    directory = _make_model_dir(sources, "TestMount")
    write_m2(directory / "TestMount.m2", [(0, "creature\\Sub\\TestMount.blp")])
    write_skin(directory / "TestMount00.skin", [0])
    write_skin(directory / "TestMount01.skin", [0])
    (directory / "TestMount_lod01.skin").write_bytes(b"x")
    (directory / "TestMount.blp").write_bytes(b"x")
    (directory / "Unused.blp").write_bytes(b"x")
    write_m2(directory / "OtherMount.m2", [(0, "creature\\Sub\\OtherMount.blp")])

    result = compute_closure(_make_mount("TestMount", "creature\\Sub\\TestMount.m2"))

    shipped = {item.relative for item in result.files}
    assert shipped == {
        "Sub/TestMount.m2",
        "Sub/TestMount00.skin",
        "Sub/TestMount01.skin",
        "Sub/TestMount.blp",
    }
    assert result.complete


def test_closure_uses_texture_variation(sources: Path) -> None:
    """替换槽（type 11）用 CreatureDisplayInfo 的变体名解析贴图。"""
    directory = _make_model_dir(sources, "TestMount")
    write_m2(directory / "TestMount.m2", [(11, "")])
    write_skin(directory / "TestMount00.skin", [0])
    (directory / "TestMount_blue.blp").write_bytes(b"x")

    result = compute_closure(
        _make_mount(
            "TestMount",
            "creature\\Sub\\TestMount.m2",
            variations=["TestMount_blue", None, None],
        )
    )

    shipped = {item.relative for item in result.files}
    assert "Sub/TestMount_blue.blp" in shipped
    assert result.complete


def test_closure_excludes_official_external_textures(sources: Path) -> None:
    """指向 item/spells 等官方根目录的贴图不由我们发布。"""
    directory = _make_model_dir(sources, "TestMount")
    write_m2(
        directory / "TestMount.m2",
        [(0, "item\\objectcomponents\\weapon\\orbreflect.blp")],
    )

    result = compute_closure(_make_mount("TestMount", "creature\\Sub\\TestMount.m2"))

    assert {item.relative for item in result.files} == {"Sub/TestMount.m2"}
    assert any("orbreflect" in item for item in result.external)


def test_closure_reports_missing_texture(sources: Path) -> None:
    """被引用但本地缺失的贴图要报出来（白模风险）。"""
    directory = _make_model_dir(sources, "TestMount")
    write_m2(directory / "TestMount.m2", [(0, "creature\\Sub\\Missing.blp")])
    write_skin(directory / "TestMount00.skin", [0])

    result = compute_closure(_make_mount("TestMount", "creature\\Sub\\TestMount.m2"))

    assert not result.complete
    assert any("Missing.blp" in item for item in result.missing)


def test_closure_includes_external_anim(sources: Path) -> None:
    """flags 不含 0x130 位的序列读外部 .anim，必须进补丁。"""
    directory = _make_model_dir(sources, "TestMount")
    write_m2(directory / "TestMount.m2", [], animations=[make_anim_record(99)])
    (directory / "TestMount0099-00.anim").write_bytes(b"AFM2" + b"\x00" * 20)

    result = compute_closure(_make_mount("TestMount", "creature\\Sub\\TestMount.m2"))

    assert "Sub/TestMount0099-00.anim" in {item.relative for item in result.files}
    assert not result.excluded


def test_closure_uses_anim_variation_in_filename(sources: Path) -> None:
    """外部 .anim 文件名按 <模型名><animID:04d>-<variation:02d>.anim 推导。"""
    directory = _make_model_dir(sources, "TestMount")
    write_m2(directory / "TestMount.m2", [], animations=[make_anim_record(99, 1)])
    (directory / "TestMount0099-01.anim").write_bytes(b"AFM2" + b"\x00" * 20)

    result = compute_closure(_make_mount("TestMount", "creature\\Sub\\TestMount.m2"))

    assert "Sub/TestMount0099-01.anim" in {item.relative for item in result.files}


def test_closure_skips_embedded_anim(sources: Path) -> None:
    """flags 含 0x20 位是内嵌序列，即使磁盘上有同名 .anim 也不发。"""
    directory = _make_model_dir(sources, "TestMount")
    write_m2(directory / "TestMount.m2", [], animations=[make_anim_record(99, flags=0x20)])
    (directory / "TestMount0099-00.anim").write_bytes(b"AFM2" + b"\x00" * 20)

    result = compute_closure(_make_mount("TestMount", "creature\\Sub\\TestMount.m2"))

    assert "Sub/TestMount0099-00.anim" not in {item.relative for item in result.files}
    assert not result.excluded


def test_closure_excludes_out_of_range_anim(sources: Path) -> None:
    """骨骼轨道键块越出 .anim 末尾的外部动画不发进补丁（会让客户端崩溃）。"""
    directory = _make_model_dir(sources, "TestMount")
    write_m2(
        directory / "TestMount.m2",
        [],
        animations=[make_anim_record(99)],
        bone_times_pair=(2, 4096),
    )
    (directory / "TestMount0099-00.anim").write_bytes(b"AFM2" + b"\x00" * 20)

    result = compute_closure(_make_mount("TestMount", "creature\\Sub\\TestMount.m2"))

    assert "Sub/TestMount0099-00.anim" not in {item.relative for item in result.files}
    assert result.excluded
    assert "越界" in result.excluded[0]["reason"]


def test_closure_includes_in_range_bone_track_anim(sources: Path) -> None:
    """键块落在 .anim 末尾之内（含 AFM2 8 字节头偏移）的外部动画正常发布。"""
    directory = _make_model_dir(sources, "TestMount")
    write_m2(
        directory / "TestMount.m2",
        [],
        animations=[make_anim_record(99)],
        bone_times_pair=(1, 8),
    )
    (directory / "TestMount0099-00.anim").write_bytes(b"AFM2" + b"\x00" * 20)

    result = compute_closure(_make_mount("TestMount", "creature\\Sub\\TestMount.m2"))

    assert "Sub/TestMount0099-00.anim" in {item.relative for item in result.files}
    assert not result.excluded


def test_closure_reports_missing_model(sources: Path) -> None:
    """模型文件找不到时闭包不成立。"""
    _make_model_dir(sources, "TestMount")

    result = compute_closure(_make_mount("TestMount", "creature\\Sub\\Absent.m2"))

    assert result.model_file is None
    assert not result.complete
