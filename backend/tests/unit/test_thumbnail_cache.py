"""缩略图缓存服务单元测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import settings
from app.preview.thumbnail_cache import (
    clear_thumbnails,
    get_or_create_thumbnail,
    get_thumbnail_path,
    is_cache_valid,
)

REAL_BLP = settings.sources_dir / "icons" / "interface" / "icons" / "inv_hippo_green.blp"


@pytest.mark.skipif(not REAL_BLP.exists(), reason="缺少真实 BLP 源文件")
def test_get_thumbnail_path() -> None:
    path = get_thumbnail_path(REAL_BLP, size=(64, 64))
    assert "64x64" in str(path)
    assert str(path).endswith("inv_hippo_green.blp.webp")


@pytest.mark.skipif(not REAL_BLP.exists(), reason="缺少真实 BLP 源文件")
def test_cache_miss_then_hit(tmp_path: Path) -> None:
    from app.core.config import settings

    original_thumbnails_dir = settings.thumbnails_dir
    settings.thumbnails_dir = tmp_path
    try:
        cache_path = get_or_create_thumbnail(REAL_BLP, size=(32, 32))
        assert cache_path.exists()

        # 缓存应被判定为有效
        assert is_cache_valid(cache_path, REAL_BLP) is True

        # 第二次调用直接返回缓存
        second = get_or_create_thumbnail(REAL_BLP, size=(32, 32))
        assert second == cache_path
    finally:
        settings.thumbnails_dir = original_thumbnails_dir


@pytest.mark.skipif(not REAL_BLP.exists(), reason="缺少真实 BLP 源文件")
def test_clear_thumbnails(tmp_path: Path) -> None:
    from app.core.config import settings

    original_thumbnails_dir = settings.thumbnails_dir
    settings.thumbnails_dir = tmp_path
    try:
        cache = get_or_create_thumbnail(REAL_BLP, size=(16, 16))
        assert cache.exists()
        count = clear_thumbnails(size=(16, 16))
        assert count >= 1
        assert not cache.exists()
    finally:
        settings.thumbnails_dir = original_thumbnails_dir


@pytest.mark.skipif(not REAL_BLP.exists(), reason="缺少真实 BLP 源文件")
def test_lossless_cache_is_isolated_from_lossy(tmp_path: Path) -> None:
    """无损编码落独立缓存目录，不与同尺寸有损缓存互相覆盖。"""
    from app.core.config import settings

    original_thumbnails_dir = settings.thumbnails_dir
    settings.thumbnails_dir = tmp_path
    try:
        lossy = get_or_create_thumbnail(REAL_BLP, size=(32, 32))
        lossless = get_or_create_thumbnail(REAL_BLP, size=(32, 32), lossless=True)

        assert lossy.is_relative_to(tmp_path / "32x32")
        assert lossless.is_relative_to(tmp_path / "32x32-lossless")
        assert lossy.exists() and lossless.exists()
        assert b"VP8L" in lossless.read_bytes()[:64]
        assert b"VP8L" not in lossy.read_bytes()[:64]

        # 有损缓存再生成也不会碰无损文件
        assert get_thumbnail_path(REAL_BLP, size=(32, 32), lossless=True) == lossless
    finally:
        settings.thumbnails_dir = original_thumbnails_dir
