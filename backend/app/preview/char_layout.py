r"""玩家种族模型的贴图类型槽合成布局（外观选择 + CharSections 行 → 各层落位）。

玩家种族模型（HumanMale / OrcMale / …）的 M2 贴表格不是文件名而是「贴图类型」
（1 身体、2 面部、6 头发、7 胡须、8 内衣），客户端按固定布局把 CharSections 给出的
若干层叠成每槽一张合成图。本模块只负责「外观选择 + section 行 → 画布尺寸 + 各层
落位」：section 行由 :mod:`app.preview.char_sections` 从 DBC 解析，像素合成由
:mod:`app.preview.composite` 完成。

3.3.5 客户端的合成布局（按模型 UV 像素对齐反推）：

- 身体槽（画布 = 肤色贴图原尺寸）：肤色贴图铺满；面部 Upper / Lower 缩放到半宽后
  贴在左下角（Lower 贴底，Upper 紧贴其上），胡须 Upper / Lower 同位叠加。
- 面部 / 胡须槽（画布宽 = Lower 原宽）：Upper 在顶部、Lower 在其下，胡须层同位叠加。
- 头发 / 内衣槽：单层，贴图原尺寸铺满；发型无贴图（光头 / 无胡须）时给 1×1 透明画布，
  让对应的透明测试几何体整体消失而不是渲染成白模。

层文件按客户端目录结构放在资源目录下（``Character\Human\Male\…``），缺文件的层
直接跳过；基础层缺失则整个槽不返回。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from app.preview.composite import CompositeLayer, Rect

BODY_TYPE = 1
FACE_TYPE = 2
HAIR_TYPE = 6
FACIAL_HAIR_TYPE = 7
UNDERWEAR_TYPE = 8
SLOT_TYPES = frozenset({BODY_TYPE, FACE_TYPE, HAIR_TYPE, FACIAL_HAIR_TYPE, UNDERWEAR_TYPE})

# CharSections.Section：0 肤色、1 面部、2 胡须、3 头发、4 内衣
SECTION_SKIN = 0
SECTION_FACE = 1
SECTION_FACIAL_HAIR = 2
SECTION_HAIR = 3
SECTION_UNDERWEAR = 4

# CharSections 行的三个贴图名：(Texture1, Texture2, Texture3)
SectionKey = tuple[int, int, int, int, int]
SectionTable = dict[SectionKey, tuple[str, str, str]]


@dataclass(frozen=True)
class TextureSlot:
    """一个 M2 贴图类型槽的合成配方（``layers`` 为空表示全透明画布）。"""

    texture_type: int
    width: int
    height: int
    layers: tuple[CompositeLayer, ...]


@dataclass(frozen=True)
class CharacterAppearance:
    """CreatureDisplayInfoExtra 里的外观选择。"""

    race: int
    sex: int
    skin: int
    face: int
    hair_style: int
    hair_color: int
    facial_hair: int


def _client_file(resource_dir: Path, client_path: str) -> Path | None:
    """把客户端路径映射到资源目录下的文件（保留客户端目录结构，大小写不敏感）。"""
    if not client_path:
        return None
    relative = Path(client_path.replace("\\", "/"))
    candidate = resource_dir / relative
    if candidate.is_file():
        return candidate
    # 磁盘目录名大小写可能与客户端路径不一致；逐级按小写名步进，
    # 不能用 rglob(name)：pattern 保留原始大小写，在大小写敏感的文件系统上匹配不到
    current = resource_dir
    for part in relative.parts:
        match = next((p for p in current.iterdir() if p.name.lower() == part.lower()), None)
        if match is None:
            return None
        current = match
    return current if current.is_file() else None


def _base_file(resource_dir: Path, client_path: str) -> Path | None:
    """基础层文件：路径为空返回 None；路径非空但文件缺失抛 FileNotFoundError 以整槽放弃。"""
    found = _client_file(resource_dir, client_path)
    if found is None and client_path:
        raise FileNotFoundError(client_path)
    return found


def _image_size(path: Path) -> tuple[int, int]:
    with Image.open(path) as image:
        return image.size


def _scaled_height(native_width: int, native_height: int, target_width: int) -> int:
    return max(1, round(native_height * target_width / native_width))


def _overlay_layers(
    resource_dir: Path, overlays: Iterable[tuple[str | None, Rect | None]]
) -> list[CompositeLayer]:
    layers: list[CompositeLayer] = []
    for client_path, rect in overlays:
        if not client_path or rect is None:
            continue
        file = _client_file(resource_dir, client_path)
        if file is not None:
            layers.append(CompositeLayer(file, *rect))
    return layers


def _body_slot(
    appearance: CharacterAppearance, sections: SectionTable, resource_dir: Path
) -> TextureSlot | None:
    def section(kind: int, variation: int, color: int) -> tuple[str, str, str] | None:
        return sections.get((appearance.race, appearance.sex, kind, variation, color))

    skin = section(SECTION_SKIN, 0, appearance.skin)
    skin_file = _base_file(resource_dir, skin[0] if skin else "")
    if skin_file is None:
        return None
    width, height = _image_size(skin_file)
    layers = [CompositeLayer(skin_file, 0, 0, width, height)]

    face = section(SECTION_FACE, appearance.face, appearance.skin)
    facial = section(SECTION_FACIAL_HAIR, appearance.facial_hair, appearance.hair_color)
    face_lower = _client_file(resource_dir, face[0] if face else "")
    if face_lower is None:
        return TextureSlot(BODY_TYPE, width, height, tuple(layers))
    face_width = width // 2
    lower_height = _scaled_height(*_image_size(face_lower), face_width)
    lower_rect: Rect = (0, height - lower_height, face_width, lower_height)
    face_upper = _client_file(resource_dir, face[1] if face else "")
    if face_upper is None:
        upper_rect = None
    else:
        upper_height = _scaled_height(*_image_size(face_upper), face_width)
        upper_rect = (0, height - lower_height - upper_height, face_width, upper_height)

    layers.extend(
        _overlay_layers(
            resource_dir,
            (
                (face[1] if face else None, upper_rect),
                (face[0] if face else None, lower_rect),
                (facial[1] if facial else None, upper_rect),
                (facial[0] if facial else None, lower_rect),
            ),
        )
    )
    return TextureSlot(BODY_TYPE, width, height, tuple(layers))


def _stacked_slot(
    texture_type: int,
    base: tuple[str, str, str] | None,
    overlay: tuple[str, str, str] | None,
    resource_dir: Path,
) -> TextureSlot | None:
    """Upper 在顶、Lower 在其下的双层面部布局。

    无 section 行给 1×1 透明画布；Lower 有路径但缺文件则整槽放弃。
    """
    if base is None:
        return TextureSlot(texture_type, 1, 1, ())
    lower_file = _base_file(resource_dir, base[0])
    if lower_file is None:
        return None
    lower_width, lower_height = _image_size(lower_file)
    upper_file = _client_file(resource_dir, base[1])
    if upper_file is None:
        upper_rect = None
        upper_height = 0
    else:
        upper_height = _scaled_height(*_image_size(upper_file), lower_width)
        upper_rect = (0, 0, lower_width, upper_height)
    lower_rect: Rect = (0, upper_height, lower_width, lower_height)
    layers = [CompositeLayer(lower_file, *lower_rect)]
    if upper_file is not None and upper_rect is not None:
        layers.append(CompositeLayer(upper_file, *upper_rect))
    if overlay is not None:
        layers.extend(
            _overlay_layers(resource_dir, ((overlay[1], upper_rect), (overlay[0], lower_rect)))
        )
    return TextureSlot(texture_type, lower_width, lower_height + upper_height, tuple(layers))


def _single_layer_slot(
    texture_type: int, client_path: str, resource_dir: Path
) -> TextureSlot | None:
    """单层槽（头发 / 内衣）：路径为空 → 1×1 透明画布；文件缺失 → None。"""
    if not client_path:
        return TextureSlot(texture_type, 1, 1, ())
    file = _client_file(resource_dir, client_path)
    if file is None:
        return None
    width, height = _image_size(file)
    return TextureSlot(texture_type, width, height, (CompositeLayer(file, 0, 0, width, height),))


def build_slot(
    texture_type: int,
    appearance: CharacterAppearance,
    sections: SectionTable,
    resource_dir: Path,
) -> TextureSlot | None:
    """按贴图类型取 CharSections 行并套用对应布局。

    Args:
        texture_type: M2 贴表格里的贴图类型（须在 ``SLOT_TYPES`` 内）。
        appearance: 形态的外观选择。
        sections: CharSections 索引。
        resource_dir: 模型资源目录（层文件按客户端目录结构放在其下）。

    Returns:
        合成配方；该槽不该出现或基础层文件缺失时为 None。

    Raises:
        FileNotFoundError: 基础层在 DBC 里有路径但文件缺失。
    """

    def section(kind: int, variation: int, color: int) -> tuple[str, str, str] | None:
        return sections.get((appearance.race, appearance.sex, kind, variation, color))

    facial = section(SECTION_FACIAL_HAIR, appearance.facial_hair, appearance.hair_color)
    if texture_type == BODY_TYPE:
        return _body_slot(appearance, sections, resource_dir)
    if texture_type == FACE_TYPE:
        return _stacked_slot(
            FACE_TYPE, section(SECTION_FACE, appearance.face, appearance.skin), facial, resource_dir
        )
    if texture_type == FACIAL_HAIR_TYPE:
        return _stacked_slot(FACIAL_HAIR_TYPE, facial, None, resource_dir)
    if texture_type == HAIR_TYPE:
        hair = section(SECTION_HAIR, appearance.hair_style, appearance.hair_color)
        return _single_layer_slot(HAIR_TYPE, hair[0] if hair else "", resource_dir)
    underwear = section(SECTION_UNDERWEAR, 0, appearance.skin)
    return _single_layer_slot(UNDERWEAR_TYPE, underwear[0] if underwear else "", resource_dir)
