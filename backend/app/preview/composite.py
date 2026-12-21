"""多层贴图合成缓存：把若干 .blp 按落位叠成一张无损 WebP。

玩家种族模型的贴图类型槽（身体 / 面部 / 头发 …）在客户端是实时合成的，这里在
服务端按同样布局离线合成并缓存：``workspace/assets/composite/{摘要}.webp``，
缓存键取画布尺寸与各层（路径 + 落位 + 源文件 mtime/size）的摘要。
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from app.core.config import settings
from app.preview.blp_decoder import decode_blp_to_image

Size = tuple[int, int]
Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class CompositeLayer:
    """合成贴图的一层：源文件与它在画布上的落位（像素，左上原点）。"""

    path: Path
    x: int
    y: int
    width: int
    height: int


def _relative(path: Path) -> str:
    try:
        return path.relative_to(settings.project_root).as_posix()
    except ValueError:
        return str(path)


def composite_cache_path(size: Size, layers: tuple[CompositeLayer, ...]) -> Path:
    """按画布尺寸与各层（路径、落位、源文件 mtime/size）计算缓存路径。"""
    parts = [f"{size[0]}x{size[1]}"]
    for layer in layers:
        stat = layer.path.stat()
        parts.append(
            f"{_relative(layer.path)}@{layer.x},{layer.y},{layer.width},{layer.height}"
            f"@{stat.st_mtime_ns},{stat.st_size}"
        )
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:24]
    return settings.assets_dir / "composite" / f"{digest}.webp"


def compose_layers(size: Size, layers: tuple[CompositeLayer, ...]) -> Image.Image:
    """把各层按落位 alpha 合成到透明画布上（层尺寸与落位不符时缩放到落位）。"""
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    for layer in layers:
        image = decode_blp_to_image(layer.path).convert("RGBA")
        if image.size != (layer.width, layer.height):
            image = image.resize((layer.width, layer.height), Image.Resampling.LANCZOS)
        canvas.alpha_composite(image, dest=(layer.x, layer.y))
    return canvas


def get_or_create_composite(size: Size, layers: tuple[CompositeLayer, ...]) -> Path:
    """获取合成贴图，缓存命中直接返回，否则合成后原子写入缓存。

    Args:
        size: 画布尺寸。
        layers: 自底向上的各层（可为空，得到全透明画布）。

    Returns:
        缓存文件路径。

    Raises:
        FileNotFoundError: 某层源文件不存在。
        ValueError: 某层无法解码或落位非法。
    """
    cache_path = composite_cache_path(size, layers)
    if cache_path.exists():
        return cache_path

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = cache_path.with_name(f"{cache_path.stem}.{os.getpid()}.tmp")
    compose_layers(size, layers).save(temp_path, format="WEBP", lossless=True, method=4)
    temp_path.replace(cache_path)
    return cache_path
