r"""客户端档案链状态：解析客户端当前实际生效的内容。

背景
----
MPQ 里的 DBC 是**整文件覆盖**：编号大的补丁里出现同名文件，就把小编号的
整张表顶掉。因此「我们的补丁」绝不能让客户端已有的内容变少——要么把客户端
的表并进我们发布的表，要么就别发布这张表。

档案链**不读客户端卷**（2026-12-01 起卷加载逻辑已移除），由两段自存基线构成：

* **patch-5 全量内容基线** ``workspace/patch5-baseline/patch-zhCN-5.mpq``
  —— 1 年前自制的 MCC 全量内容包（29441 文件：发行方图标库、历史坐骑资产、
  18 张 DBC），以发行方档案身份注册、槽位 5。它既是打包的底包（整包铺进
  staging，见 ``mount_patch_builder._baseline``），也是 DBC 合并的发行方基线；
* **正式补丁基线** ``workspace/baseline/baseline.mpq`` + dist 现存批次
  —— publish 成功时滚动的快照，是行保全校验与合并的「我们已发布状态」依据。

基线里的 DBC 一律是**路径形态** ``DBFilesClient\\Item.dbc``。历史上客户端卷上
的 patch-zhCN-5 曾是数字形态（``File%08d.dbc``，整档案重命名混淆），为此实现
过按参照物双向 ID 重合的数字形态识别；卷加载移除后链上不再有数字形态档案，
识别逻辑一并删除。

规则：按加载顺序**逆序**遍历档案，路径形态命中即生效；补丁合并取各档案副本
的**并集**——玩家删掉某个补丁后，生效的就会变成旧副本，我们发布的表少了
那些行，客户端就会掉内容。
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import logging
import shutil
import struct
import subprocess
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.services import patch_paths, patch_store
from app.services.dbc_reader import WDBC_HEADER_SIZE

logger = logging.getLogger(__name__)


def listing_cache_dir() -> Path:
    """档案文件清单缓存目录（调用时读 settings）。"""
    return settings.workspace_dir / "client-state" / "listings"


def table_cache_dir() -> Path:
    """DBC 表提取缓存目录（调用时读 settings）。"""
    return settings.workspace_dir / "client-state" / "tables"


# 正式补丁基线快照：publish 成功时滚动更新（补丁本体 + 元数据）。
# dist 批次可能被下线删除（复用槽位流程先删后发），快照保证删除后
# 行保全校验与补丁合并仍有客户端基线可依。
BASELINE_MPQ_NAME = "baseline.mpq"
BASELINE_META_NAME = "baseline.json"

MPQCLI_TIMEOUT = 300


class ArchiveRole(StrEnum):
    """档案角色，决定加载优先级分组。"""

    PUBLISHER = "publisher"
    OURS = "ours"


# 分组序号：数字越大越后加载 ⇒ 同路径内容越优先。
ROLE_GROUP = {
    ArchiveRole.PUBLISHER: 2,
    ArchiveRole.OURS: 3,
}


@dataclass(frozen=True)
class ClientArchive:
    """客户端档案（一个 MPQ）。

    Attributes:
        path: 档案磁盘路径。
        role: 角色，决定优先级分组。
        priority: 组内序号，越大越后加载。
        label: 展示名（文件名）。
    """

    path: Path
    role: ArchiveRole
    priority: int
    label: str

    @property
    def order_key(self) -> tuple[int, int]:
        """排序键：组号 + 组内序号，升序即加载顺序。"""
        return (ROLE_GROUP[self.role], self.priority)


@dataclass(frozen=True)
class ResolvedFile:
    """客户端当前生效的一个文件。

    Attributes:
        archive: 生效来源档案。
        inner_path: 档案内原始路径（反斜杠）。
        form: 形态标识：``path``（DBFilesClient 路径形态）/ ``asset``
            （普通资源）。
    """

    archive: ClientArchive
    inner_path: str
    form: str


def normalize_path(path: str) -> str:
    """归档内路径归一：小写 + 反斜杠分隔（客户端按小写路径哈希）。"""
    return path.replace("/", "\\").lower()


def mpq_listing(archive_path: Path) -> dict[str, str]:
    """列举 MPQ 档案内容：归一化路径 → 原始路径。"""
    try:
        proc = subprocess.run(
            [str(patch_paths.mpqcli_path()), "list", str(archive_path)],
            capture_output=True,
            text=True,
            timeout=MPQCLI_TIMEOUT,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise ClientStateError(f"列举档案失败：{archive_path.name}（{exc}）") from exc
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()[-200:]
        raise ClientStateError(f"列举档案失败：{archive_path.name}（{stderr}）")
    entries: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        original = line.strip()
        if not original:
            continue
        entries[normalize_path(original)] = original
    return entries


def mpq_read(archive_path: Path, inner_path: str) -> bytes:
    """读取 MPQ 档案内文件的原始字节。"""
    try:
        proc = subprocess.run(
            [str(patch_paths.mpqcli_path()), "read", inner_path, str(archive_path)],
            capture_output=True,
            timeout=MPQCLI_TIMEOUT,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise ClientStateError(f"读取档案文件失败：{inner_path}（{exc}）") from exc
    if proc.returncode != 0:
        stderr = (proc.stderr or b"").decode("utf-8", errors="replace").strip()[-200:]
        raise ClientStateError(f"读取档案文件失败：{inner_path}（{stderr}）")
    return proc.stdout


class ClientStateError(RuntimeError):
    """客户端状态读取失败。"""


class ClientState:
    """客户端当前生效内容的只读视图。

    档案链 = patch-5 全量内容基线（发行方，槽位 5）+ 正式补丁快照 / dist
    现存批次（OURS，见 :meth:`published_archives`）。典型用法::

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
        self._listings: dict[Path, dict[str, str]] = {}
        self._published: list[ClientArchive] | None = None
        self._evicted: set[tuple[str, str]] = set()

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
            snapshot = patch_paths.baseline_dir() / BASELINE_MPQ_NAME
            if snapshot.is_file():
                number = 0
                label = BASELINE_MPQ_NAME
                meta_path = patch_paths.baseline_dir() / BASELINE_META_NAME
                if meta_path.is_file():
                    try:
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        meta = None
                    if isinstance(meta, dict):
                        number = int(meta.get("patch_number") or 0)
                        label = str(meta.get("patch_file") or label)
                archives.append(ClientArchive(snapshot, ArchiveRole.OURS, number, label))
            for manifest_path in sorted(
                patch_paths.dist_dir().glob(f"*/{patch_store.MANIFEST_JSON}")
            ):
                manifest = patch_store.load_batch_manifest(manifest_path.parent)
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
        patch-5 原版；我们已发布的补丁走 :meth:`published_archives`。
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

    def _variant_name(self, archive: ClientArchive, suffix: str) -> str:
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
        for archive in [*self.archives(), *self.published_archives()]:
            if archive.label == label:
                live.add(self._variant_name(archive, suffix))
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
        cache_file = listing_dir / self._variant_name(archive, ".txt")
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

    def _table_cache_target(self, archive: ClientArchive, filename: str) -> Path:
        """表缓存路径：档案 label + 磁盘身份（mtime/大小）。

        同槽位重发后档案同名（dist 批次 label 恒为 ``patch-zhCN-N.mpq``），
        只按 label 缓存会串档——上一批的旧表被当成现行基线参与合并。
        """
        return table_cache_dir() / self._variant_name(archive, "") / filename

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
        data = self.read_archive_file(resolved.archive.path, resolved.inner_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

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


def dbc_shape(data: bytes) -> tuple[int, int, int] | None:
    """读取 WDBC 头：(记录数, 字段数, 记录长度)；非 WDBC 返回 None。"""
    if len(data) < WDBC_HEADER_SIZE or data[:4] != b"WDBC":
        return None
    record_count, field_count, record_size, _ = struct.unpack_from("<4I", data, 4)
    return record_count, field_count, record_size


def dbc_ids(data: bytes) -> set[int]:
    """读取 WDBC 全部记录的 ID 列（第 0 字段）。"""
    if len(data) < WDBC_HEADER_SIZE or data[:4] != b"WDBC":
        return set()
    record_count, _field_count, record_size, _ = struct.unpack_from("<4I", data, 4)
    ids: set[int] = set()
    for index in range(record_count):
        offset = WDBC_HEADER_SIZE + index * record_size
        if offset + 4 > len(data):
            break
        ids.add(struct.unpack_from("<I", data, offset)[0])
    return ids


def dbc_row_digests(data: bytes) -> dict[int, bytes]:
    """每行记录的 8 字节摘要（ID → 摘要），用于比对同 ID 行的内容。

    只留摘要不留整行：Spell.dbc 有 5 万行、每行 936 字节，整行留着太占内存。
    """
    if len(data) < WDBC_HEADER_SIZE or data[:4] != b"WDBC":
        return {}
    record_count, _field_count, record_size, _ = struct.unpack_from("<4I", data, 4)
    digests: dict[int, bytes] = {}
    for index in range(record_count):
        offset = WDBC_HEADER_SIZE + index * record_size
        if offset + record_size > len(data):
            break
        rid = struct.unpack_from("<I", data, offset)[0]
        digests[rid] = hashlib.blake2b(data[offset : offset + record_size], digest_size=8).digest()
    return digests


@functools.lru_cache(maxsize=1)
def get_client_state() -> ClientState:
    """进程级客户端状态（单例）。"""
    return ClientState(full_baseline_mpq=settings.patch5_baseline_mpq)


def reset_client_state() -> None:
    """重置单例（配置变更或测试用）。"""
    get_client_state.cache_clear()
