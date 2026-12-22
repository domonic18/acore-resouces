"""玩家种族贴图类型槽（CharSections 链）解析单元测试。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.config import settings
from app.preview import char_sections
from app.preview.char_layout import TextureSlot
from app.preview.char_sections import resolve_char_texture_slots
from tests.factories import make_blp2_paletted, make_string_block, make_wdbc

RACE_HUMAN, SEX_MALE = 1, 0
EXTRA_ID = 6544
SKIN, FACE, HAIR_STYLE, HAIR_COLOR, FACIAL_HAIR = 9, 1, 6, 0, 2
Appearance = tuple[int, int, int, int, int, int, int]

# 层名 → (客户端路径, 原尺寸)；尺寸取小值以便手算落位。
TEXTURES: dict[str, tuple[str, tuple[int, int]]] = {
    "skin": ("Character\\Human\\Male\\HumanMaleSkin00_09.blp", (8, 8)),
    "face_lower": ("Character\\Human\\Male\\HumanMaleFaceLower01_09.blp", (4, 2)),
    "face_upper": ("Character\\Human\\Male\\HumanMaleFaceUpper01_09.blp", (4, 1)),
    "pelvis": ("Character\\Human\\Male\\HumanMaleNakedPelvisSkin00_09.blp", (3, 3)),
    "hair": ("Character\\Human\\Hair02_00.blp", (2, 4)),
    "scalp": ("Character\\Human\\ScalpLowerHair02_00.blp", (4, 2)),
    "facial_lower": ("Character\\Human\\FacialLowerHair02_00.blp", (4, 2)),
    "facial_upper": ("Character\\Human\\FacialUpperHair02_00.blp", (4, 1)),
}


@pytest.fixture(autouse=True)
def _clear_table_cache() -> Iterator[None]:
    char_sections._table_cache.clear()
    yield
    char_sections._table_cache.clear()


@pytest.fixture
def char_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """CharSections / CDIExtra 迷你 DBC + 带客户端目录结构的模型资源目录。"""
    monkeypatch.setattr(settings, "wow_dbc_dir", tmp_path / "dbc")
    _write_char_dbcs(tmp_path / "dbc")
    return _write_model_dir(tmp_path / "model")


def _write_char_dbcs(
    dbc_dir: Path,
    appearance: Appearance = (
        RACE_HUMAN,
        SEX_MALE,
        SKIN,
        FACE,
        HAIR_STYLE,
        HAIR_COLOR,
        FACIAL_HAIR,
    ),
) -> None:
    """写迷你 CharSections（每个 section 一行）与 CreatureDisplayInfoExtra（一行 21 字段）。"""
    dbc_dir.mkdir(parents=True, exist_ok=True)
    paths = {key: value[0] for key, value in TEXTURES.items()}
    block, offsets = make_string_block(*paths.values())
    offset = dict(zip(paths, offsets, strict=True))
    rows = [
        [1, RACE_HUMAN, SEX_MALE, 0, offset["skin"], 0, 0, 0, 0, SKIN],
        [2, RACE_HUMAN, SEX_MALE, 1, offset["face_lower"], offset["face_upper"], 0, 0, FACE, SKIN],
        [
            3,
            RACE_HUMAN,
            SEX_MALE,
            2,
            offset["facial_lower"],
            offset["facial_upper"],
            0,
            0,
            FACIAL_HAIR,
            HAIR_COLOR,
        ],
        [4, RACE_HUMAN, SEX_MALE, 3, offset["hair"], offset["scalp"], 0, 0, HAIR_STYLE, HAIR_COLOR],
        [5, RACE_HUMAN, SEX_MALE, 4, offset["pelvis"], 0, 0, 0, 0, SKIN],
    ]
    (dbc_dir / "CharSections.dbc").write_bytes(make_wdbc(rows, field_count=10, string_block=block))
    extra = [[EXTRA_ID, *appearance, *([0] * 13)]]
    (dbc_dir / "CreatureDisplayInfoExtra.dbc").write_bytes(make_wdbc(extra, field_count=21))


def _write_model_dir(resource_dir: Path, *, lowercase: bool = False) -> Path:
    """按客户端目录结构写各层 BLP（索引全 0 的调色板 BLP2，尺寸按 TEXTURES）。"""
    for client_path, size in TEXTURES.values():
        relative = Path(client_path.replace("\\", "/"))
        if lowercase:
            relative = Path(*(part.lower() for part in relative.parts))
        path = resource_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        width, height = size
        path.write_bytes(make_blp2_paletted(width, height, bytes(width * height)))
    return resource_dir


def _remove(resource_dir: Path, key: str) -> None:
    (resource_dir / TEXTURES[key][0].replace("\\", "/")).unlink()


def _rects(slot: TextureSlot) -> list[tuple[str, int, int, int, int]]:
    return [(layer.path.name, layer.x, layer.y, layer.width, layer.height) for layer in slot.layers]


def test_body_slot_layout(char_workspace: Path) -> None:
    """身体槽：肤色铺满，面部 Upper/Lower 缩到半宽贴在左下角，胡须层同位叠加。"""
    (slot,) = resolve_char_texture_slots(EXTRA_ID, char_workspace, {1})

    assert (slot.texture_type, slot.width, slot.height) == (1, 8, 8)
    assert _rects(slot) == [
        ("HumanMaleSkin00_09.blp", 0, 0, 8, 8),
        ("HumanMaleFaceUpper01_09.blp", 0, 5, 4, 1),
        ("HumanMaleFaceLower01_09.blp", 0, 6, 4, 2),
        ("FacialUpperHair02_00.blp", 0, 5, 4, 1),
        ("FacialLowerHair02_00.blp", 0, 6, 4, 2),
    ]


def test_face_and_facial_slots_are_stacked(char_workspace: Path) -> None:
    """面部 / 胡须槽：Upper 在顶、Lower 在其下叠成一张，面部槽再叠胡须层。"""
    face, facial = resolve_char_texture_slots(EXTRA_ID, char_workspace, {7, 2})

    assert (face.texture_type, face.width, face.height) == (2, 4, 3)
    assert _rects(face) == [
        ("HumanMaleFaceLower01_09.blp", 0, 1, 4, 2),
        ("HumanMaleFaceUpper01_09.blp", 0, 0, 4, 1),
        ("FacialUpperHair02_00.blp", 0, 0, 4, 1),
        ("FacialLowerHair02_00.blp", 0, 1, 4, 2),
    ]
    assert (facial.texture_type, facial.width, facial.height) == (7, 4, 3)
    assert [layer.path.name for layer in facial.layers] == [
        "FacialLowerHair02_00.blp",
        "FacialUpperHair02_00.blp",
    ]


def test_hair_and_underwear_single_layer(char_workspace: Path) -> None:
    """头发 / 内衣槽：单层贴图原尺寸铺满。"""
    hair, underwear = resolve_char_texture_slots(EXTRA_ID, char_workspace, {8, 6})

    assert (hair.texture_type, hair.width, hair.height) == (6, 2, 4)
    assert _rects(hair) == [("Hair02_00.blp", 0, 0, 2, 4)]
    assert (underwear.texture_type, underwear.width, underwear.height) == (8, 3, 3)
    assert [layer.path.name for layer in underwear.layers] == ["HumanMaleNakedPelvisSkin00_09.blp"]


def test_bald_and_clean_shaven_are_transparent_canvases(char_workspace: Path) -> None:
    """光头 / 无胡须（无 section 行）：对应槽给 1×1 透明画布让测试几何体消失。"""
    _write_char_dbcs(settings.wow_dbc_dir, (RACE_HUMAN, SEX_MALE, SKIN, FACE, 0, HAIR_COLOR, 0))

    slots = resolve_char_texture_slots(EXTRA_ID, char_workspace, {6, 7})

    assert [(slot.texture_type, slot.width, slot.height, slot.layers) for slot in slots] == [
        (6, 1, 1, ()),
        (7, 1, 1, ()),
    ]


def test_body_slot_without_face_lower_keeps_skin_only(char_workspace: Path) -> None:
    """面部 Lower 缺文件时身体槽退化为仅肤色层。"""
    _remove(char_workspace, "face_lower")

    (slot,) = resolve_char_texture_slots(EXTRA_ID, char_workspace, {1})

    assert _rects(slot) == [("HumanMaleSkin00_09.blp", 0, 0, 8, 8)]


def test_missing_overlay_layer_is_skipped(char_workspace: Path) -> None:
    """叠加层（胡须 Lower）缺文件只跳过该层，其余层照常。"""
    _remove(char_workspace, "facial_lower")

    (slot,) = resolve_char_texture_slots(EXTRA_ID, char_workspace, {1})

    assert [layer.path.name for layer in slot.layers] == [
        "HumanMaleSkin00_09.blp",
        "HumanMaleFaceUpper01_09.blp",
        "HumanMaleFaceLower01_09.blp",
        "FacialUpperHair02_00.blp",
    ]


def test_missing_base_or_single_layer_file_drops_slot(char_workspace: Path) -> None:
    """基础层 / 单层槽的文件缺失时整槽放弃，只返回仍可用的槽。"""
    for key in ("skin", "facial_lower", "hair"):
        _remove(char_workspace, key)

    slots = resolve_char_texture_slots(EXTRA_ID, char_workspace, {1, 6, 7, 8})

    assert [slot.texture_type for slot in slots] == [8]


def test_client_file_matches_case_insensitively(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """磁盘目录大小写与客户端路径不一致时按大小写不敏感回退命中。"""
    monkeypatch.setattr(settings, "wow_dbc_dir", tmp_path / "dbc")
    _write_char_dbcs(tmp_path / "dbc")
    resource_dir = _write_model_dir(tmp_path / "model", lowercase=True)

    (slot,) = resolve_char_texture_slots(EXTRA_ID, resource_dir, {6})

    assert slot.layers[0].path.is_file()
    assert slot.layers[0].path.name.lower() == "hair02_00.blp"


def test_returns_empty_without_types_tables_or_appearance(char_workspace: Path) -> None:
    """非玩家种族贴图类型 / 无外观 ID / 外观行缺失 / DBC 缺失均为空列表。"""
    assert resolve_char_texture_slots(EXTRA_ID, char_workspace, {0, 11, 13}) == []
    assert resolve_char_texture_slots(0, char_workspace, {1}) == []
    assert resolve_char_texture_slots(999999, char_workspace, {1}) == []

    (settings.wow_dbc_dir / "CharSections.dbc").unlink()
    assert resolve_char_texture_slots(EXTRA_ID, char_workspace, {1}) == []


def test_corrupt_dbc_is_not_cached(char_workspace: Path) -> None:
    """损坏的 DBC 视为缺失且不进缓存，修复后立即生效。"""
    path = settings.wow_dbc_dir / "CreatureDisplayInfoExtra.dbc"
    original = path.read_bytes()
    path.write_bytes(b"broken")
    assert resolve_char_texture_slots(EXTRA_ID, char_workspace, {6}) == []

    path.write_bytes(original)
    assert len(resolve_char_texture_slots(EXTRA_ID, char_workspace, {6})) == 1
