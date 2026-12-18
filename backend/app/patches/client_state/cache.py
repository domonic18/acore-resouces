"""档案清单与 DBC 表提取的磁盘缓存：变体命名、陈旧变体淘汰与读写。"""

from __future__ import annotations

import contextlib
import logging
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path

from app.core.config import settings
from app.patches.client_state.archives import ClientArchive, ResolvedFile, mpq_listing

logger = logging.getLogger(__name__)


def listing_cache_dir() -> Path:
    """档案文件清单缓存目录（调用时读 settings）。"""
    return settings.workspace_dir / "client-state" / "listings"


def table_cache_dir() -> Path:
    """DBC 表提取缓存目录（调用时读 settings）。"""
    return settings.workspace_dir / "client-state" / "tables"


def variant_name(archive: ClientArchive, suffix: str) -> str:
    """缓存变体名 = 档案 label + 磁盘身份（mtime/大小）+ 缓存形态后缀。

    写入与淘汰必须共用这一处：两处各拼一次字符串，只要淘汰端漏掉后缀
    （listing 的 ``.txt``），就会把链上另一份同名档案的现行缓存删掉。
    """
    try:
        stat = archive.path.stat()
        ident = f"{stat.st_mtime_ns}-{stat.st_size}"
    except OSError:
        ident = "unknown"
    return f"{archive.label}-{ident}{suffix}"


class ArchiveCache:
    """档案清单与表提取的磁盘缓存。

    缓存键含档案磁盘身份（mtime/大小），同槽位重发后档案同名内容已换，
    旧键永远不再命中，由 :meth:`_evict_stale_variants` 清理。
    """

    def __init__(
        self,
        *,
        live_archives: Callable[[], Sequence[ClientArchive]],
        read: Callable[[Path, str], bytes],
    ) -> None:
        """初始化缓存。

        Args:
            live_archives: 返回链上现行档案（淘汰旧变体时据此保留现行键）。
            read: 档案内文件读取函数 ``(档案路径, 档案内路径) -> 字节``。
        """
        self._live_archives = live_archives
        self._read = read
        self._listings: dict[Path, dict[str, str]] = {}
        self._evicted: set[tuple[str, str]] = set()

    def _evict_stale_variants(self, cache_dir: Path, label: str, keep: str, suffix: str) -> None:
        """删除同一档案 label 下不再命中的缓存变体，只留 ``keep`` 与链上现行档案的。

        缓存键含磁盘身份（mtime/大小），槽位复用重发后档案同名内容已换，
        旧键永远不会再命中——不清就无限堆积。链上多个档案可能同名（快照
        baseline.mpq 与 dist 批次的 label 都是 ``patch-zhCN-N.mpq``），它们
        各自的现行键都要保住。每个 (缓存目录, label) 每进程只清一次。

        Args:
            cache_dir: listings 或 tables 缓存目录。
            label: 档案 label（``patch-zhCN-N.mpq``）。
            keep: 本次读取要用的变体名，恒保留。
            suffix: 该缓存的变体名后缀，与写入端保持一致。
        """
        key = (str(cache_dir), label)
        if key in self._evicted:
            return
        if not cache_dir.is_dir():
            return
        live = {keep}
        for archive in self._live_archives():
            if archive.label == label:
                live.add(variant_name(archive, suffix))
        prefix = f"{label}-"
        for entry in cache_dir.iterdir():
            if entry.name in live:
                continue
            if entry.name != label and not entry.name.startswith(prefix):
                continue
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                with contextlib.suppress(OSError):
                    entry.unlink()
        # 清理成功后才记已清——中途异常时下次读取还能重试
        self._evicted.add(key)

    def listing(self, archive: ClientArchive) -> dict[str, str]:
        """档案内文件清单：归一化路径 → 原始路径。

        结果按（档案 mtime/体积）缓存到 workspace/client-state/listings，
        避免每次构建都重新列举上百 MB 的档案。
        """
        cached = self._listings.get(archive.path)
        if cached is not None:
            return cached
        listing_dir = listing_cache_dir()
        cache_file = listing_dir / variant_name(archive, ".txt")
        self._evict_stale_variants(listing_dir, archive.label, cache_file.name, ".txt")
        entries: dict[str, str] | None = None
        if cache_file.is_file():
            try:
                entries = {}
                for line in cache_file.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    normalized, _, original = line.partition("\t")
                    entries[normalized] = original
            except OSError:
                entries = None
        if entries is None:
            entries = mpq_listing(archive.path)
            try:
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(
                    "\n".join(f"{k}\t{v}" for k, v in entries.items()), encoding="utf-8"
                )
            except OSError:
                logger.warning("档案清单缓存写入失败：%s", cache_file)
        self._listings[archive.path] = entries
        return entries

    def _table_cache_target(self, archive: ClientArchive, filename: str) -> Path:
        """表缓存路径：档案 label + 磁盘身份（mtime/大小）。

        同槽位重发后档案同名（dist 批次 label 恒为 ``patch-zhCN-N.mpq``），
        只按 label 缓存会串档——上一批的旧表被当成现行基线参与合并。
        """
        return table_cache_dir() / variant_name(archive, "") / filename

    def extract_table(self, resolved: ResolvedFile, name: str | None = None) -> Path:
        """把客户端生效的表落到本地缓存目录，返回可读文件路径。

        Args:
            resolved: 已解析的生效文件。
            name: 落盘文件名（逻辑表名）；缺省用档案内原名。
        """
        target = self._table_cache_target(resolved.archive, name or Path(resolved.inner_path).name)
        self._evict_stale_variants(
            table_cache_dir(), resolved.archive.label, target.parent.name, ""
        )
        if target.is_file() and target.stat().st_size > 0:
            return target
        data = self._read(resolved.archive.path, resolved.inner_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target
