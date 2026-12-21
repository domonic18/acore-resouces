"""BLP 解码服务单元测试。"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from app.core.config import settings
from app.preview.blp_decoder import decode_blp_to_image, decode_blp_to_webp, save_image_as_webp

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
