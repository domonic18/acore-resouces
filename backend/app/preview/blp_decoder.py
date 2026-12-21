"""BLP 贴图解码服务。

使用 Pillow 直接读取 Blizzard 的 `.blp` 格式并输出为 WebP。
Pillow 从较新版本开始已内置 BLP 读取支持，因此本模块无需额外依赖；
唯一例外是带独立 alpha 平面的调色板 BLP2（Pillow 会把 alpha 读成全 0），
这种文件手动解码。
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

from PIL import Image

# BLP2 头：宽高在 0x0C，第一级 mip 偏移/长度在 0x14，调色板（256 × BGRA）在 0x94。
_BLP2_PALETTE_OFFSET = 0x94
_BLP2_PALETTE_SIZE = 256 * 4
_ENCODING_PALETTED = 1
_ALPHA_DEPTH_8 = 8
_ALPHA_DEPTH_4 = 4


def _decode_blp2_paletted_alpha(data: bytes) -> Image.Image | None:
    """解码带独立 alpha 平面的调色板 BLP2；不是这种布局时返回 None。

    Args:
        data: 文件完整字节。

    Returns:
        RGBA 图像；文件不符合该布局时返回 None（交给 Pillow）。
    """
    if data[:4] != b"BLP2" or len(data) < _BLP2_PALETTE_OFFSET + _BLP2_PALETTE_SIZE:
        return None
    encoding, alpha_depth = data[8], data[9]
    if encoding != _ENCODING_PALETTED or alpha_depth == 0:
        return None
    width, height = struct.unpack_from("<2I", data, 12)
    mip_offset = struct.unpack_from("<I", data, 20)[0]
    mip_size = struct.unpack_from("<I", data, 84)[0]
    pixel_count = width * height
    alpha_bytes = (pixel_count * alpha_depth + 7) // 8
    if mip_size < pixel_count + alpha_bytes:
        return None

    palette = data[_BLP2_PALETTE_OFFSET : _BLP2_PALETTE_OFFSET + _BLP2_PALETTE_SIZE]
    indices = data[mip_offset : mip_offset + pixel_count]
    alpha_plane = data[mip_offset + pixel_count : mip_offset + pixel_count + alpha_bytes]
    if alpha_depth == _ALPHA_DEPTH_8:
        alpha_values = alpha_plane
    elif alpha_depth == _ALPHA_DEPTH_4:
        alpha_values = bytes(
            (alpha_plane[i // 2] >> 4 if i % 2 == 0 else alpha_plane[i // 2] & 0x0F) * 17
            for i in range(pixel_count)
        )
    else:
        alpha_values = bytes(
            255 if alpha_plane[i // 8] >> (7 - i % 8) & 1 else 0 for i in range(pixel_count)
        )

    rgba = bytearray(pixel_count * 4)
    for i, index in enumerate(indices):
        rgba[i * 4 : i * 4 + 3] = palette[index * 4 : index * 4 + 3]
        rgba[i * 4 + 3] = alpha_values[i]
    image = Image.frombytes("RGBA", (width, height), bytes(rgba))
    blue, green, red, alpha = image.split()
    return Image.merge("RGBA", (red, green, blue, alpha))


def decode_blp_to_image(input_path: Path) -> Image.Image:
    """将 .blp 文件解码为 Pillow Image 对象。

    Args:
        input_path: 原始 .blp 文件路径。

    Returns:
        RGB 或 RGBA 模式的 Pillow Image。

    Raises:
        FileNotFoundError: 输入文件不存在。
        ValueError: 解码失败或格式不支持。
    """
    if not input_path.exists():
        raise FileNotFoundError(f"BLP 文件不存在：{input_path}")

    try:
        manual = _decode_blp2_paletted_alpha(input_path.read_bytes())
    except (struct.error, ValueError):
        manual = None
    if manual is not None:
        return manual

    try:
        with Image.open(input_path) as image:
            if image.mode in ("RGBA", "P"):
                return image.convert("RGBA")
            return image.convert("RGB")
    except Exception as exc:
        raise ValueError(f"无法解码 BLP 文件 {input_path}: {exc}") from exc


def save_image_as_webp(
    image: Image.Image,
    output_path: Path,
    *,
    quality: int = 85,
    max_size: tuple[int, int] | None = None,
    lossless: bool = False,
) -> None:
    """将 Pillow Image 保存为 WebP。

    Args:
        image: Pillow Image 对象。
        output_path: 输出 WebP 路径。
        quality: WebP 质量，默认 85（无损模式下忽略）。
        max_size: 若指定，先将图像缩放到不超过该尺寸。
        lossless: True 时无损编码（3D 模型贴图用，避免 alpha 边缘与色带伪影）。
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if max_size is not None:
        image.thumbnail(max_size)

    save_kwargs: dict[str, Any] = {"quality": quality, "method": 4}
    if lossless or image.mode == "RGBA":
        save_kwargs["lossless"] = lossless

    image.save(output_path, "WEBP", **save_kwargs)


def decode_blp_to_webp(
    input_path: Path,
    output_path: Path,
    *,
    max_size: tuple[int, int] | None = None,
    quality: int = 85,
    lossless: bool = False,
) -> Path:
    """将 .blp 文件解码并保存为 WebP。

    Args:
        input_path: 原始 .blp 文件路径。
        output_path: 输出 WebP 路径。
        max_size: 若指定，生成缩略图尺寸。
        quality: WebP 质量。
        lossless: True 时无损编码。

    Returns:
        输出文件路径。
    """
    image = decode_blp_to_image(input_path)
    save_image_as_webp(image, output_path, max_size=max_size, quality=quality, lossless=lossless)
    return output_path
