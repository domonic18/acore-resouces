"""BLP 解码服务单元测试。"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from app.core.config import settings
from app.preview.blp_decoder import decode_blp_to_image, decode_blp_to_webp, save_image_as_webp
from tests.factories import make_blp2_paletted

REAL_BLP = settings.sources_dir / "icons" / "interface" / "icons" / "inv_hippo_green.blp"


@pytest.mark.skipif(not REAL_BLP.exists(), reason="缺少真实 BLP 源文件")
def test_decode_blp_to_image() -> None:
    image = decode_blp_to_image(REAL_BLP)
    assert image.size == (64, 64)
    assert image.mode == "RGBA"


@pytest.mark.skipif(not REAL_BLP.exists(), reason="缺少真实 BLP 源文件")
def test_decode_blp_to_webp(tmp_path: Path) -> None:
    output = tmp_path / "output.webp"
    result = decode_blp_to_webp(REAL_BLP, output)
    assert result == output
    assert output.exists()
    assert output.stat().st_size > 0


def test_lossless_webp_uses_vp8l_and_roundtrips_alpha(tmp_path: Path) -> None:
    """无损模式写 VP8L 块，带半透明像素也能逐值还原；有损模式不是 VP8L。"""
    image = Image.new("RGBA", (8, 8), (200, 30, 90, 128))
    lossless = tmp_path / "lossless.webp"
    lossy = tmp_path / "lossy.webp"

    save_image_as_webp(image, lossless, lossless=True)
    save_image_as_webp(image, lossy)

    assert b"VP8L" in lossless.read_bytes()[:64]
    assert b"VP8L" not in lossy.read_bytes()[:64]
    with Image.open(lossless) as decoded:
        assert decoded.convert("RGBA").getpixel((0, 0)) == (200, 30, 90, 128)


def test_decode_missing_file() -> None:
    missing = Path("/nonexistent/missing.blp")
    with pytest.raises(FileNotFoundError):
        decode_blp_to_image(missing)


def test_decode_paletted_blp2_with_alpha_plane(tmp_path: Path) -> None:
    """带独立 alpha 平面的调色板 BLP2：alpha 取自平面而非调色板，RGB 按 BGR 还原。"""
    path = tmp_path / "scalp.blp"
    path.write_bytes(
        make_blp2_paletted(
            2,
            2,
            indices=bytes([0, 1, 2, 3]),
            palette=[(255, 0, 0), (0, 255, 0), (0, 0, 255), (1, 2, 3)],
            alpha_depth=8,
            alpha=bytes([0, 64, 128, 255]),
        )
    )

    image = decode_blp_to_image(path)

    assert image.mode == "RGBA"
    assert image.getpixel((0, 0)) == (255, 0, 0, 0)
    assert image.getpixel((1, 0)) == (0, 255, 0, 64)
    assert image.getpixel((0, 1)) == (0, 0, 255, 128)
    assert image.getpixel((1, 1)) == (1, 2, 3, 255)


def test_decode_paletted_blp2_4bit_alpha_nibbles(tmp_path: Path) -> None:
    """4 位 alpha 平面按高半字节优先展开并放大到 0–255。"""
    path = tmp_path / "nibble.blp"
    path.write_bytes(
        make_blp2_paletted(2, 2, bytes([9] * 4), alpha_depth=4, alpha=bytes([0xF0, 0x80]))
    )

    image = decode_blp_to_image(path)

    assert [image.getpixel((i % 2, i // 2))[3] for i in range(4)] == [255, 0, 136, 0]


def test_decode_paletted_blp2_without_alpha_falls_back_to_pillow(tmp_path: Path) -> None:
    """无 alpha 平面的调色板 BLP2 仍走 Pillow（RGB 模式）。"""
    path = tmp_path / "skin.blp"
    path.write_bytes(make_blp2_paletted(2, 2, bytes([3, 3, 3, 3]), palette=[(7, 8, 9)] * 4))

    image = decode_blp_to_image(path)

    assert image.mode == "RGB"
    assert image.getpixel((0, 0)) == (7, 8, 9)
