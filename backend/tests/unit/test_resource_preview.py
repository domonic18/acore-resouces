"""原生形态预览解析与资源级预览目标单元测试。"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.config import settings
from app.preview import char_sections, native_display
from app.preview.native_display import resolve_native_display
from app.preview.resource_preview import (
    build_model_preview,
    resolve_preview_target,
    select_main_m2,
    variation_slots_from_resource,
)
from tests.factories import make_costume, make_mount, write_m2, write_skin
from tests.unit.test_char_sections import EXTRA_ID, _write_char_dbcs, _write_model_dir
from tests.unit.test_dbc_reader import _make_string_block, _write_dbc

CDI_RECORD_SIZE = 16 * 4
CMD_RECORD_SIZE = 28 * 4


@pytest.fixture(autouse=True)
def _clear_dbc_cache() -> Iterator[None]:
    native_display._dbc_cache.clear()
    char_sections._table_cache.clear()
    yield
    native_display._dbc_cache.clear()
    char_sections._table_cache.clear()


def _write_native_dbc(
    dbc_dir: Path,
    *,
    display_id: int = 16174,
    model_id: int = 156,
    extended_display_info_id: int = 0,
) -> None:
    """写 mini CreatureDisplayInfo / CreatureModelData：一个带两个贴图变体的形态。"""
    dbc_dir.mkdir(parents=True, exist_ok=True)
    block, offsets = _make_string_block(
        "Creature\\FleshGolem\\FleshGolem.m2",
        "FleshGolemSkinGray1",
        "FleshGolemSkinGray2",
    )
    cdi_record = struct.pack(
        "<16I",
        display_id,
        model_id,
        0,
        extended_display_info_id,
        0x3F800000,
        0,
        offsets["FleshGolemSkinGray1"],
        offsets["FleshGolemSkinGray2"],
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
    )
    _write_dbc(dbc_dir / "CreatureDisplayInfo.dbc", [cdi_record], block, CDI_RECORD_SIZE)

    cmd_fields = [0] * 28
    cmd_fields[0] = model_id
    cmd_fields[2] = offsets["Creature\\FleshGolem\\FleshGolem.m2"]
    _write_dbc(
        dbc_dir / "CreatureModelData.dbc",
        [struct.pack("<28I", *cmd_fields)],
        block,
        CMD_RECORD_SIZE,
    )


@pytest.fixture
def preview_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """把 project_root / sources / wow_dbc 都指向临时目录。"""
    monkeypatch.setattr(settings, "project_root", tmp_path)
    monkeypatch.setattr(settings, "sources_dir", tmp_path / "sources")
    monkeypatch.setattr(settings, "wow_dbc_dir", tmp_path / "dbc")
    return tmp_path


def test_resolve_native_display_maps_dbc_model_and_variations(preview_workspace: Path) -> None:
    """CDI → CMD 反查模型名与三槽贴图变体，目录约定 sources/costumes/native-{id}。"""
    _write_native_dbc(preview_workspace / "dbc")

    info = resolve_native_display(16174)

    assert info is not None
    assert info.display_id == 16174
    assert info.model_id == 156
    assert info.model_name == "Creature\\FleshGolem\\FleshGolem.m2"
    assert info.texture_variations == ("FleshGolemSkinGray1", "FleshGolemSkinGray2", "")
    assert info.extended_display_info_id == 0
    assert info.model_folder == "native-16174"
    assert info.resource_dir == preview_workspace / "sources" / "costumes" / "native-16174"


def test_resolve_native_display_missing_display_or_files(preview_workspace: Path) -> None:
    """形态不存在 / DBC 缺失 / DBC 损坏均返回 None。"""
    assert resolve_native_display(16174) is None

    _write_native_dbc(preview_workspace / "dbc")
    assert resolve_native_display(999999) is None

    (preview_workspace / "dbc" / "CreatureDisplayInfo.dbc").write_bytes(b"broken")
    assert resolve_native_display(16174) is None


def test_resolve_native_display_tolerates_missing_model_row(preview_workspace: Path) -> None:
    """CDI 存在但 CMD 缺该行时仍返回形态，model_name 为 None。"""
    dbc_dir = preview_workspace / "dbc"
    dbc_dir.mkdir()
    block, _ = _make_string_block("unused")
    cdi_record = struct.pack("<16I", 16174, 156, *([0] * 14))
    _write_dbc(dbc_dir / "CreatureDisplayInfo.dbc", [cdi_record], block, CDI_RECORD_SIZE)

    info = resolve_native_display(16174)

    assert info is not None
    assert info.model_id == 156
    assert info.model_name is None


def test_resolve_preview_target_custom_costs_and_mount(preview_workspace: Path) -> None:
    """自定义模型款直接用 model_folder + asset_root，并读取 YAML 变体槽与 ModelName。"""
    mount = make_mount(
        1,
        model_folder="mx",
        dbc={
            "creature_model_data": {"model_name": "Creature\\Mx\\Mx.m2"},
            "creature_display_info": {"texture_variation_1": "mx_blue", "texture_variation_2": " "},
        },
    )
    target = resolve_preview_target(mount)
    assert target is not None
    assert target.model_folder == "mx"
    assert target.resource_type == "mount"
    assert target.resource_dir == preview_workspace / "sources" / "mounts" / "mx"
    assert target.model_name == "Creature\\Mx\\Mx.m2"
    assert target.texture_variations == ("mx_blue", "", "")
    assert target.native is False

    costume = make_costume(1, model_folder="lichking", asset_root="npcs")
    costume_target = resolve_preview_target(costume)
    assert costume_target is not None
    assert costume_target.resource_dir == preview_workspace / "sources" / "npcs" / "lichking"
    assert variation_slots_from_resource(costume) == ("", "", "")


def test_resolve_preview_target_native_costume(preview_workspace: Path) -> None:
    """原生 display 变装经本地 DBC 映射到 native-{display_id}，查不到返回 None。"""
    _write_native_dbc(preview_workspace / "dbc")

    target = resolve_preview_target(make_costume(1))

    assert target is not None
    assert target.native is True
    assert target.model_folder == "native-16174"
    assert target.resource_type == "costume"
    assert target.model_name == "Creature\\FleshGolem\\FleshGolem.m2"
    assert target.texture_variations == ("FleshGolemSkinGray1", "FleshGolemSkinGray2", "")

    unresolved = make_costume(2)
    unresolved.costume.display_id = 999999
    assert resolve_preview_target(unresolved) is None


def test_select_main_m2_prefers_model_name_and_excludes_lod(preview_workspace: Path) -> None:
    """优先匹配 ModelName 词干；否则选最短且排除 _lod/_saddle。"""
    folder = preview_workspace / "m2s"
    folder.mkdir()
    files = [folder / name for name in ("Chaos.m2", "Chaos_lod.m2", "Chaos_saddle.m2")]
    assert select_main_m2(files, "Creature\\Mx\\Chaos.m2").name == "Chaos.m2"
    unordered = [files[2], files[1], files[0]]
    assert select_main_m2(unordered).name == "Chaos.m2"
    assert select_main_m2([files[1], files[2]]).name == "Chaos_lod.m2"


def test_build_model_preview_available_with_variations(preview_workspace: Path) -> None:
    """完整模型目录返回 available、主 m2、skin/blp 清单与贴图变体槽。"""
    folder = preview_workspace / "sources" / "mounts" / "mx"
    folder.mkdir(parents=True)
    write_m2(folder / "Mx.m2", textures=[(0, "Mx.blp")])
    write_skin(folder / "Mx00.skin")
    (folder / "Mx.blp").write_bytes(b"dummy")

    target = resolve_preview_target(
        make_mount(
            1,
            model_folder="mx",
            dbc={"creature_display_info": {"texture_variation_1": "v"}},
        )
    )
    assert target is not None
    preview = build_model_preview(target)

    assert preview.status == "available"
    assert preview.model_folder == "mx"
    assert preview.main_m2 == "sources/mounts/mx/Mx.m2"
    assert preview.skin_files == ["sources/mounts/mx/Mx00.skin"]
    assert preview.blp_files == ["sources/mounts/mx/Mx.blp"]
    assert preview.texture_variations == ["v", "", ""]
    assert preview.texture_slots == []
    assert "texture_slots" not in preview.model_dump(exclude_unset=True)
    assert preview.metadata is not None


def test_build_model_preview_player_race_texture_slots(preview_workspace: Path) -> None:
    """原生玩家种族变装：按 CDI.ExtendedDisplayInfoID 解析 CharSections 合成配方随响应返回。"""
    dbc_dir = preview_workspace / "dbc"
    _write_native_dbc(dbc_dir, extended_display_info_id=EXTRA_ID)
    _write_char_dbcs(dbc_dir)
    folder = preview_workspace / "sources" / "costumes" / "native-16174"
    folder.mkdir(parents=True)
    write_m2(folder / "FleshGolem.m2", textures=[(1, ""), (6, ""), (2, "")])
    write_skin(folder / "FleshGolem00.skin")
    _write_model_dir(folder)

    target = resolve_preview_target(make_costume(1))
    assert target is not None
    assert target.extended_display_info_id == EXTRA_ID
    preview = build_model_preview(target)

    slots = preview.texture_slots
    assert [(slot.texture_type, slot.width, slot.height) for slot in slots] == [
        (1, 8, 8),
        (2, 4, 3),
        (6, 2, 4),
    ]
    assert [(layer.path, layer.x, layer.y) for layer in slots[0].layers[:2]] == [
        ("sources/costumes/native-16174/Character/Human/Male/HumanMaleSkin00_09.blp", 0, 0),
        ("sources/costumes/native-16174/Character/Human/Male/HumanMaleFaceUpper01_09.blp", 0, 5),
    ]
    assert "texture_slots" in preview.model_dump(exclude_unset=True)


def test_build_model_preview_not_found_and_skin_missing(preview_workspace: Path) -> None:
    """目录不存在 / 无 .m2 返回 not_found，缺 skin 时 status=skin_missing。"""
    missing = resolve_preview_target(make_mount(1, model_folder="absent"))
    assert missing is not None
    missing_preview = build_model_preview(missing)
    assert missing_preview.status == "not_found"
    assert missing_preview.texture_variations == ["", "", ""]
    assert "模型目录不存在" in (missing_preview.message or "")

    empty_dir = preview_workspace / "sources" / "mounts" / "empty"
    empty_dir.mkdir(parents=True)
    empty_preview = build_model_preview(resolve_preview_target(make_mount(2, model_folder="empty")))
    assert empty_preview.status == "not_found"
    assert empty_preview.message == "未找到 .m2 文件"

    no_skin_dir = preview_workspace / "sources" / "mounts" / "noskin"
    no_skin_dir.mkdir(parents=True)
    write_m2(no_skin_dir / "NoSkin.m2")
    skin_preview = build_model_preview(resolve_preview_target(make_mount(3, model_folder="noskin")))
    assert skin_preview.status == "skin_missing"
