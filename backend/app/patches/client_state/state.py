"""客户端当前生效内容的只读视图：档案链发现、正式补丁基线与路径解析。"""

from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Any

from app.core import paths
from app.core.config import settings
from app.patches import store
from app.patches.client_state.archives import (
    BASELINE_META_NAME,
    BASELINE_MPQ_NAME,
    ArchiveRole,
    ClientArchive,
    ClientStateError,
    ResolvedFile,
    mpq_read,
    normalize_path,
)
from app.patches.client_state.cache import ArchiveCache
from app.patches.client_state.dbc_bytes import dbc_shape


class ClientState:
    """客户端当前生效内容的只读视图。

    档案链 = patch-5 全量内容基线（发行方，槽位 5）+ 正式补丁快照 / dist
    现存批次（OURS，同为 5 号、同名覆盖发行方 5 号，见 :meth:`published_archives`）。
    典型用法::

        state = get_client_state()
        resolved = state.resolve_dbc("Item.dbc")
    """

    def __init__(self, *, full_baseline_mpq: Path | None = None) -> None:
        """初始化客户端状态视图。

        Args:
            full_baseline_mpq: patch-5 全量内容基线档案。None 时不注册
                （测试隔离用；生产由 ``get_client_state`` 传入配置项）。
        """
        self.full_baseline_mpq = full_baseline_mpq
        self._archives: list[ClientArchive] | None = None
        self._published: list[ClientArchive] | None = None
        self._cache = ArchiveCache(
            live_archives=lambda: [*self.archives(), *self.published_archives()],
            read=self.read_archive_file,
        )

    # ---------------------------------------------------------------- 档案

    @property
    def available(self) -> bool:
        """发行方基线是否可用（patch-5 基线已注册且文件存在）。"""
        return bool(self.archives())

    def archives(self) -> list[ClientArchive]:
        """按加载顺序（低→高优先级）返回发行方档案链。"""
        if self._archives is None:
            self._archives = self._discover_archives()
        return self._archives

    def publisher_archives(self) -> list[ClientArchive]:
        """发行方档案——补丁合并的基线。"""
        return [a for a in self.archives() if a.role is not ArchiveRole.OURS]

    # ------------------------------------------------- 正式补丁基线（自存）

    def published_archives(self) -> list[ClientArchive]:
        """正式补丁基线档案：workspace/baseline 快照 + dist 现存批次。

        基线语义：玩家客户端在装上我们的正式补丁后的生效状态。快照
        baseline.mpq 由 publish 成功时滚动写入；dist 现存批次是冗余保险
        （快照缺失时兜底，例如老版本升级上来还没跑过新 publish）。
        两者并存时行集合取并集，快照通常已覆盖 dist 批次。
        """
        if self._published is None:
            archives: list[ClientArchive] = []
            snapshot = paths.baseline_dir() / BASELINE_MPQ_NAME
            if snapshot.is_file():
                number = 0
                label = BASELINE_MPQ_NAME
                meta_path = paths.baseline_dir() / BASELINE_META_NAME
                if meta_path.is_file():
                    try:
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        meta = None
                    if isinstance(meta, dict):
                        number = int(meta.get("patch_number") or 0)
                        label = str(meta.get("patch_file") or label)
                archives.append(ClientArchive(snapshot, ArchiveRole.OURS, number, label))
            for manifest_path in sorted(paths.dist_dir().glob(f"*/{store.MANIFEST_JSON}")):
                manifest = store.load_batch_manifest(manifest_path.parent)
                if manifest.patch_file is None or manifest.patch_number is None:
                    continue
                mpq = manifest_path.parent / manifest.patch_file
                if mpq.is_file() and mpq != snapshot:
                    archives.append(
                        ClientArchive(
                            mpq, ArchiveRole.OURS, manifest.patch_number, manifest.patch_file
                        )
                    )
            archives.sort(key=lambda a: a.priority)
            self._published = archives
        return self._published

    def has_baseline(self) -> bool:
        """是否存在正式补丁基线（自存快照或 dist 现存批次）。"""
        return bool(self.published_archives())

    def baseline_table_copies(self, table: str) -> list[ResolvedFile]:
        """各正式补丁基线档案里该表（路径形态）的副本，编号降序（最新在前）。

        Args:
            table: 逻辑表名（如 ``Item.dbc``）。

        Returns:
            副本列表；基线里没有该表时为空。
        """
        copies: list[ResolvedFile] = []
        for archive in sorted(self.published_archives(), key=lambda a: a.priority, reverse=True):
            original = self.listing(archive).get(normalize_path(f"DBFilesClient\\{table}"))
            if original is None:
                original = self._probe_table(archive, table)
            if original is not None:
                copies.append(ResolvedFile(archive, original, "path"))
        return copies

    def _probe_table(self, archive: ClientArchive, table: str) -> str | None:
        """混淆档案按路径形态显式探测表，命中返回档案内路径。

        混淆剥除 (listfile) 后 ``mpqcli list`` 只剩 ``FileXXXXXXXX.*`` 占位名，
        按清单找表必然落空——但 StormLib 按路径哈希仍能直接读出文件。探测
        只吞「文件不存在」；档案损坏等真实读取错误照常抛出，不许静默当成
        「基线没有这张表」（那会让行保全空转、补丁丢行，2026-12-13 实锤）。
        """
        inner = f"DBFilesClient\\{table}"
        try:
            data = self.read_archive_file(archive.path, inner)
        except ClientStateError as exc:
            if "doesn't exist" in str(exc):
                return None
            raise
        return inner if dbc_shape(data) is not None else None

    def _discover_archives(self) -> list[ClientArchive]:
        """档案链：patch-5 全量内容基线（发行方，槽位 5）。

        客户端卷扫描已移除（2026-12-01）：链上的发行方内容只来自自存的
        patch-5 原版；我们已发布的补丁走 :meth:`published_archives`（同为 5 号，
        客户端侧同名覆盖它，但它的独有行仍须经 dbc_merge 并入我们发布的表）。
        """
        found: list[ClientArchive] = []
        if self.full_baseline_mpq is not None and self.full_baseline_mpq.is_file():
            found.append(
                ClientArchive(
                    self.full_baseline_mpq,
                    ArchiveRole.PUBLISHER,
                    5,
                    self.full_baseline_mpq.name,
                )
            )
        return found

    # ------------------------------------------------------------ 文件清单

    def listing(self, archive: ClientArchive) -> dict[str, str]:
        """档案内文件清单：归一化路径 → 原始路径（经磁盘缓存）。"""
        return self._cache.listing(archive)

    # ------------------------------------------------------------ 路径解析

    def resolve_asset(self, rel_path: str, *, scope: str = "all") -> ResolvedFile | None:
        """解析客户端当前生效的资源文件。

        Args:
            rel_path: 资源路径（大小写与分隔符不敏感）。
            scope: ``all`` 含我们自己的补丁；``publisher`` 只看发行方档案。

        Returns:
            生效来源；客户端没有该文件时返回 None。
        """
        target = normalize_path(rel_path)
        for archive in reversed(self._scoped_archives(scope)):
            original = self.listing(archive).get(target)
            if original is not None:
                return ResolvedFile(archive, original, "asset")
        return None

    def has_asset(self, rel_path: str, *, scope: str = "all") -> bool:
        """客户端是否已有该资源（不重复打包用）。"""
        return self.resolve_asset(rel_path, scope=scope) is not None

    def resolve_dbc(
        self,
        table_name: str,
        *,
        scope: str = "publisher",
    ) -> ResolvedFile | None:
        """解析客户端当前生效的某张 DBC 表（路径形态）。

        Args:
            table_name: 逻辑表名（如 ``Item.dbc``）。
            scope: ``publisher`` 只看发行方档案（补丁合并基线）；
                ``all`` 含我们自己的补丁。

        Returns:
            生效来源；客户端没有该表时返回 None。
        """
        copies = self.resolve_dbc_copies(table_name, scope=scope)
        return copies[0] if copies else None

    def resolve_dbc_copies(
        self,
        table_name: str,
        *,
        scope: str = "publisher",
    ) -> list[ResolvedFile]:
        """列出链上各档案里这张表（路径形态）的**全部**副本，按优先级从高到低。

        第一个是当前生效的那份。其余是会被它盖住的旧副本——补丁合并要把
        它们一并并进来：玩家删掉某个补丁后生效的就会变成旧副本，我们发布
        的表少了那些行，客户端就会掉内容。

        Args:
            table_name: 逻辑表名（如 ``Item.dbc``）。
            scope: ``publisher`` 只看发行方档案；``all`` 含我们自己的补丁。

        Returns:
            副本列表（生效的那份在最前）。
        """
        path_form = normalize_path(f"DBFilesClient\\{table_name}")
        copies: list[ResolvedFile] = []
        for archive in reversed(self._scoped_archives(scope)):
            original = self.listing(archive).get(path_form)
            if original is not None:
                copies.append(ResolvedFile(archive, original, "path"))
        return copies

    def _scoped_archives(self, scope: str) -> list[ClientArchive]:
        """按 scope 过滤档案列表。"""
        archives = self.archives()
        if scope == "publisher":
            return [a for a in archives if a.role is not ArchiveRole.OURS]
        return archives

    # ------------------------------------------------------------ 文件读取

    def read_archive_file(self, archive_path: Path, inner_path: str) -> bytes:
        """读取档案内文件的原始字节（经 mpqcli read）。"""
        return mpq_read(archive_path, inner_path)

    def extract_table(self, resolved: ResolvedFile, name: str | None = None) -> Path:
        """把客户端生效的表落到本地缓存目录，返回可读文件路径。

        Args:
            resolved: 已解析的生效文件。
            name: 落盘文件名（逻辑表名）；缺省用档案内原名。
        """
        return self._cache.extract_table(resolved, name)

    # ---------------------------------------------------------------- 报告

    def describe(self) -> dict[str, Any]:
        """客户端状态摘要（CLI/报告用）。"""
        return {
            "available": self.available,
            "archives": [
                {
                    "label": a.label,
                    "role": a.role.value,
                    "priority": a.priority,
                    "path": str(a.path),
                }
                for a in self.archives()
            ],
            "baseline": {
                "patches": [
                    {
                        "label": a.label,
                        "patch_number": a.priority,
                        "path": str(a.path),
                    }
                    for a in self.published_archives()
                ],
            },
        }


@functools.lru_cache(maxsize=1)
def get_client_state() -> ClientState:
    """进程级客户端状态（单例）。"""
    return ClientState(full_baseline_mpq=settings.patch5_baseline_mpq)


def reset_client_state() -> None:
    """重置单例（配置变更或测试用）。"""
    get_client_state.cache_clear()
