"""多层贴图合成缓存单元测试。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PIL import Image

from app.core.config import settings
from app.preview.composite import (
    CompositeLayer,
    compose_layers,
    composite_cache_path,
    get_or_create_composite,
)
from tests.factories import make_blp2_paletted


@pytest.fixture
def assets_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(settings, "project_root", tmp_path)
    monkeypatch.setattr(settings, "assets_dir", tmp_path / "assets")
    return tmp_path


def _write_solid_blp(path: Path, rgb: tuple[int, int, int]) -> Path:
    """写纯色不透明调色板 BLP2。"""
    width, height = 2, 2
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(make_blp2_paletted(width, height, bytes(4), palette=[rgb] * 256))
    return path


def test_compose_layers_stacks_in_order_and_scales(assets_workspace: Path) -> None:
    """层按顺序 alpha 叠加（后层盖前层），层尺寸与落位不符时缩放到落位。"""
    red = _write_solid_blp(assets_workspace / "red.blp", (255, 0, 0))
    blue = _write_solid_blp(assets_workspace / "blue.blp", (0, 0, 255))
    green = _write_solid_blp(assets_workspace / "green.blp", (0, 255, 0))

    canvas = compose_layers(
        (4, 4),
        (
            CompositeLayer(red, 0, 0, 2, 2),
            CompositeLayer(blue, 1, 1, 2, 2),
            CompositeLayer(green, 2, 2, 4, 4),
        ),
    )

    assert canvas.getpixel((0, 0)) == (255, 0, 0, 255)
    assert canvas.getpixel((1, 1)) == (0, 0, 255, 255)
    assert canvas.getpixel((2, 2)) == (0, 255, 0, 255)
    assert canvas.getpixel((0, 3)) == (0, 0, 0, 0)


def test_compose_layers_upscales_layer_to_rect(assets_workspace: Path) -> None:
    """1×1 层放大到落位后仍为纯色（LANCZOS 均匀）。"""
    green = _write_solid_blp(assets_workspace / "green.blp", (0, 255, 0))
    (green.parent / "px.blp").write_bytes(
        make_blp2_paletted(1, 1, bytes(1), palette=[(0, 255, 0)] * 256)
    )

    canvas = compose_layers((2, 2), (CompositeLayer(green.parent / "px.blp", 0, 0, 2, 2),))

    assert [canvas.getpixel((x, y)) for y in range(2) for x in range(2)] == [(0, 255, 0, 255)] * 4


def test_cache_key_tracks_canvas_placement_and_source_file(assets_workspace: Path) -> None:
    """缓存键由画布、落位与源文件 mtime/size 决定；任一变化即换键。"""
    red = _write_solid_blp(assets_workspace / "red.blp", (255, 0, 0))
    layer = CompositeLayer(red, 0, 0, 2, 2)

    first = composite_cache_path((4, 4), (layer,))
    assert first.parent == settings.assets_dir / "composite"
    assert composite_cache_path((4, 4), (layer,)) == first
    assert composite_cache_path((4, 4), (CompositeLayer(red, 1, 0, 2, 2),)) != first
    assert composite_cache_path((8, 4), (layer,)) != first

    stat = red.stat()
    os.utime(red, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    assert composite_cache_path((4, 4), (layer,)) != first


def test_get_or_create_writes_lossless_webp_once(assets_workspace: Path) -> None:
    """首次合成落盘为无损 WebP（保留透明像素），命中缓存直接返回不再改写。"""
    red = _write_solid_blp(assets_workspace / "red.blp", (255, 0, 0))
    layers = (CompositeLayer(red, 1, 1, 2, 2),)

    path = get_or_create_composite((4, 4), layers)
    written = path.stat().st_mtime_ns
    with Image.open(path) as image:
        assert image.format == "WEBP"
        assert image.getpixel((1, 1)) == (255, 0, 0, 255)
        assert image.getpixel((0, 0)) == (0, 0, 0, 0)
    assert b"VP8L" in path.read_bytes()[:64]

    assert get_or_create_composite((4, 4), layers) == path
    assert path.stat().st_mtime_ns == written
    assert [p.name for p in path.parent.iterdir()] == [path.name]


def test_empty_layers_yield_transparent_canvas(assets_workspace: Path) -> None:
    """无层（光头 / 无胡须）合成为全透明画布。"""
    assert compose_layers((2, 2), ()).getpixel((0, 0)) == (0, 0, 0, 0)

    with Image.open(get_or_create_composite((2, 2), ())) as image:
        assert image.convert("RGBA").getpixel((1, 1)) == (0, 0, 0, 0)


def test_missing_layer_raises_file_not_found(assets_workspace: Path) -> None:
    """某层源文件不存在时抛 FileNotFoundError，由路由转 404。"""
    with pytest.raises(FileNotFoundError):
        get_or_create_composite(
            (2, 2), (CompositeLayer(assets_workspace / "absent.blp", 0, 0, 2, 2),)
        )
