"""客户端档案链状态：解析 3.3.5a 客户端当前实际生效的内容。

背景
----
MPQ 里的 DBC 是**整文件覆盖**：编号大的补丁里出现同名文件，就把小编号的
整张表顶掉。因此「我们的补丁」绝不能让客户端已有的内容变少——要么把客户端
的表并进我们发布的表，要么就别发布这张表。

客户端的表分两种存放形态（zhCN 补丁链实测）：

* **路径形态** ``DBFilesClient\\Item.dbc``
  —— locale-zhCN / patch-zhCN / -2 / -3 / -4 / -6 用这一种；
* **数字形态** ``File00000007.dbc``
  —— patch-zhCN-5 用这一种：这份档案是我们 1 年前自制的补丁（⚠️ 不是发行方
  官方补丁），当时把该档案里**全部** 29441 个文件重命名成
  ``File%08d.<扩展名>``（扩展名保留，编号是该档案内的位置序号）。

解析规则（两条实测证据支撑）：

1. 物品 90007「远征补给包」在整条链路里只出现在 patch-zhCN-5 的**数字形态**
   Item.dbc（各路径形态 Item.dbc 都没有它），且我们发补丁之前图标正常
   ⇒ 5 号的数字形态压过了 4 号的路径形态；
2. 我们 patch-zhCN-9 的**路径形态** Item.dbc 压过了 5 号的数字形态
   （我们的坐骑物品只在 9 号里且可用）。

⇒ 规则：按加载顺序**逆序**遍历档案，任一形态命中即生效；同档案内路径形态
优先。加载顺序即客户端协议，集中定义在本模块的常量里。

两种形态都得认：patch-zhCN-6 虽然给了 Item/Spell/CMD/CDI 的路径形态，
patch-zhCN-5 的数字形态里仍有**只此一份**的行——我们 1 年前自制补丁里的
自定义物品 90007 等 7 个 Item ID，以及 Spell 80267 / CMD 104267 / CDI 140267。
补丁合并的基线因此是各档案副本的**并集**。

数字形态的文件名不含表名，且编号只是档案内的位置序号（每期补丁都可能
重新编号），因此**不能维护「File00000007 = Item」这类对照表**。本模块改为
按需识别：拿**我们自己维护的那张表**和**客户端自己的路径形态副本**当参照物，
在档案的数字形态文件里找出「ID 集合与其双向高度重合」的那一个。

门槛是**双向**重合（交集 ÷ 较大的一边），不能只看单边覆盖率：我们维护的
VehicleUIIndicator.dbc 只有 9 行，而 patch-zhCN-5 里的 SpellIcon.dbc（数字形态，
29070 行）恰好包含这 9 个 ID，单看「客户端那份覆盖了我们多少 ID」就是 100%，
会把别的表当成 VehicleUIIndicator 并进来。认不出就当作没有（宁可不合并，
也不并错表）。
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import struct
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

MPQCLI = settings.project_root / "tools" / "wow-mpq-cli" / "build" / "bin" / "mpqcli"
CLIENT_STATE_DIR = settings.project_root / "workspace" / "client-state"
LISTING_CACHE_DIR = CLIENT_STATE_DIR / "listings"
TABLE_CACHE_DIR = CLIENT_STATE_DIR / "tables"
DIST_DIR = settings.project_root / "workspace" / "dist"
DIST_SUPERSEDED_DIR = settings.project_root / "workspace" / "dist-superseded"
# 正式补丁基线快照：publish 成功时滚动更新（补丁本体 + 元数据）。
# dist 批次可能被下线删除（复用槽位流程先删后发），快照保证删除后
# 行保全校验与补丁合并仍有客户端基线可依——不依赖挂载客户端卷。
BASELINE_DIR = settings.project_root / "workspace" / "baseline"
BASELINE_MPQ_NAME = "baseline.mpq"
BASELINE_META_NAME = "baseline.json"

MPQCLI_TIMEOUT = 300

# 数字形态 DBC：File%08d.dbc
NUMERIC_DBC_RE = re.compile(r"^file\d{8}\.dbc$")
# 发行方补丁：patch-<locale>[-N].mpq
PUBLISHER_PATCH_RE = re.compile(r"^patch-(?P<locale>[a-zA-Z]{2,6})(?:-(?P<number>\d+))?$", re.I)

# 数字形态副本的识别门槛：候选与参照物的 ID 集合要双向重合到这个比例
# （交集 ÷ 较大的一边）。同一张表在客户端与我们手里是同一批 ID；结构相同
# 的别的表几乎不重合，小表被大表包含时也会得 0（见 id_overlap）。
NUMERIC_ID_OVERLAP_MIN = 0.9

# 零售档案（实测 0 张 DBC / 0 个图标，只提供美术资源）。组内相对顺序对本项目
# 无影响，仅用于资产同名碰撞的报告；补丁链顺序由编号决定。
RETAIL_ORDER = (
    "alternate",
    "lichking",
    "common",
    "common-2",
    "expansion",
    "patch",
    "patch-2",
)

# 地区档案：locale-<locale> 是表的基线，其余为地区增量。
LOCALE_ORDER = (
    "locale-{locale}",
    "base-{locale}",
    "backup-{locale}",
    "expansion-locale-{locale}",
    "lichking-locale-{locale}",
)


class ArchiveRole(StrEnum):
    """档案角色，决定加载优先级分组。"""

    RETAIL = "retail"
    LOCALE = "locale"
    PUBLISHER = "publisher"
    OURS = "ours"


# 分组序号：数字越大越后加载 ⇒ 同路径内容越优先。
ROLE_GROUP = {
    ArchiveRole.RETAIL: 0,
    ArchiveRole.LOCALE: 1,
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
class TableIdentity:
    """一张表的身份：结构 + ID 集合。

    Attributes:
        shape: (字段数, 记录长度)。
        ids: 全部记录的 ID（第一列）。
    """

    shape: tuple[int, int]
    ids: frozenset[int]


@dataclass(frozen=True)
class ResolvedFile:
    """客户端当前生效的一个文件。

    Attributes:
        archive: 生效来源档案。
        inner_path: 档案内原始路径（反斜杠）。
        form: 形态标识：``path``（DBFilesClient 路径形态）/ ``numeric``
            （File%08d 数字形态）/ ``asset``（普通资源）。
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
        proc = subprocess.run(  # noqa: S603 - 固定二进制路径 + 参数化列表
            [str(MPQCLI), "list", str(archive_path)],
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
        proc = subprocess.run(  # noqa: S603 - 固定二进制路径 + 参数化列表
            [str(MPQCLI), "read", inner_path, str(archive_path)],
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

    典型用法::

        state = ClientState()
        if state.available:
            resolved = state.resolve_dbc("Item.dbc", reference=identity)
    """

    def __init__(
        self,
        client_dir: Path | None = None,
        *,
        locale: str | None = None,
        our_patch_root: Path | None = None,
        superseded_patch_root: Path | None = None,
    ) -> None:
        """初始化客户端状态视图。

        Args:
            client_dir: 客户端 Data 目录；缺省用配置项。
            locale: 客户端地区（zhCN）；缺省用配置项。
            our_patch_root: 我们已发布补丁所在目录（用于识别「我们自己的补丁」）。
            superseded_patch_root: 已下线批次目录；同样算我们发的补丁。
        """
        self.client_dir = Path(client_dir) if client_dir else settings.wow_client_data_dir
        self.locale = locale or settings.wow_client_locale
        self.our_patch_root = our_patch_root if our_patch_root is not None else DIST_DIR
        self.superseded_patch_root = (
            superseded_patch_root if superseded_patch_root is not None else DIST_SUPERSEDED_DIR
        )
        self._archives: list[ClientArchive] | None = None
        self._listings: dict[Path, dict[str, str]] = {}
        self._numeric_tables: dict[Path, dict[str, TableIdentity]] = {}
        self._identities: dict[tuple[Path, str], TableIdentity | None] = {}
        self._published: list[ClientArchive] | None = None

    # ---------------------------------------------------------------- 档案

    @property
    def available(self) -> bool:
        """客户端目录是否可用（存在且能发现档案）。"""
        return bool(self.client_dir.is_dir()) and bool(self.archives())

    def archives(self) -> list[ClientArchive]:
        """按加载顺序（低→高优先级）返回全部档案。"""
        if self._archives is None:
            self._archives = self._discover_archives()
        return self._archives

    def publisher_archives(self) -> list[ClientArchive]:
        """发行方档案（排除我们自己的补丁）——补丁合并的基线。"""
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
            snapshot = BASELINE_DIR / BASELINE_MPQ_NAME
            if snapshot.is_file():
                number = 0
                label = BASELINE_MPQ_NAME
                meta_path = BASELINE_DIR / BASELINE_META_NAME
                if meta_path.is_file():
                    try:
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        meta = None
                    if isinstance(meta, dict):
                        number = int(meta.get("patch_number") or 0)
                        label = str(meta.get("patch_file") or label)
                archives.append(ClientArchive(snapshot, ArchiveRole.OURS, number, label))
            for manifest_path in sorted(DIST_DIR.glob("*/manifest.json")):
                try:
                    data = json.loads(manifest_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                name = data.get("patch_file")
                number = data.get("patch_number")
                if not isinstance(name, str) or not isinstance(number, int):
                    continue
                mpq = manifest_path.parent / name
                if mpq.is_file() and mpq != snapshot:
                    archives.append(ClientArchive(mpq, ArchiveRole.OURS, number, name))
            archives.sort(key=lambda a: a.priority)
            self._published = archives
        return self._published

    def has_baseline(self) -> bool:
        """是否存在正式补丁基线（自存快照或 dist 现存批次）。"""
        return bool(self.published_archives())

    def baseline_table_copies(self, table: str) -> list[ResolvedFile]:
        """各正式补丁基线档案里该表（路径形态）的副本，编号降序（最新在前）。

        我们的正式补丁用路径形态存 DBC（实测 patch-zhCN-9），因此只查
        路径形态、不做数字形态识别。

        Args:
            table: 逻辑表名（如 ``Item.dbc``）。

        Returns:
            副本列表；基线里没有该表时为空。
        """
        copies: list[ResolvedFile] = []
        for archive in sorted(self.published_archives(), key=lambda a: a.priority, reverse=True):
            original = self.listing(archive).get(normalize_path(f"DBFilesClient\\{table}"))
            if original is not None:
                copies.append(ResolvedFile(archive, original, "path"))
        return copies

    def _discover_archives(self) -> list[ClientArchive]:
        """扫描客户端目录，按角色与编号排出加载顺序。"""
        if not self.client_dir.is_dir():
            return []
        ours = self._our_patch_signatures()
        found: list[ClientArchive] = []
        for directory in (self.client_dir, self.client_dir / self.locale):
            if not directory.is_dir():
                continue
            for path in sorted(directory.iterdir()):
                if path.suffix.lower() != ".mpq" or not path.is_file():
                    continue
                archive = self._classify(path, ours)
                if archive is not None:
                    found.append(archive)
        found.sort(key=lambda a: a.order_key)
        return found

    def _classify(self, path: Path, ours: dict[str, set[int]]) -> ClientArchive | None:
        """按文件名与体积判定档案角色与组内序号。"""
        name = path.name
        stem = path.stem
        locale = self.locale
        patch_match = PUBLISHER_PATCH_RE.match(stem)
        if patch_match and patch_match.group("locale").lower() == locale.lower():
            number = int(patch_match.group("number") or 1)
            size = path.stat().st_size
            if size in ours.get(name, set()):
                return ClientArchive(path, ArchiveRole.OURS, number, name)
            return ClientArchive(path, ArchiveRole.PUBLISHER, number, name)

        for index, template in enumerate(LOCALE_ORDER):
            if stem.lower() == template.format(locale=locale).lower():
                return ClientArchive(path, ArchiveRole.LOCALE, index, name)

        for index, retail in enumerate(RETAIL_ORDER):
            if stem.lower() == retail.lower():
                return ClientArchive(path, ArchiveRole.RETAIL, index, name)

        if stem.lower().startswith(("locale", "base-", "backup-")):
            return ClientArchive(path, ArchiveRole.LOCALE, len(LOCALE_ORDER), name)
        return ClientArchive(path, ArchiveRole.RETAIL, len(RETAIL_ORDER), name)

    def _our_patch_signatures(self) -> dict[str, set[int]]:
        """我们已发布补丁的文件名 → 体积集合（用于把客户端目录里的同款识别为「我们的」）。

        同名补丁会被反复覆盖（每次发版都占用同一个最高槽位），所以同一文件名
        可能有多个历史体积；客户端里那份只要体积对得上就是我们的补丁。
        已下线的批次也要算——`dist-superseded/` 里的批次同样是我们发的。
        """
        signatures: dict[str, set[int]] = {}
        for root in self._our_patch_roots():
            if not root.is_dir():
                continue
            for manifest_path in sorted(root.glob("*/manifest.json")):
                try:
                    data = json.loads(manifest_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                name = data.get("patch_file")
                size = data.get("patch_size_bytes")
                if isinstance(name, str) and isinstance(size, int):
                    signatures.setdefault(name, set()).add(size)
        return signatures

    def _our_patch_roots(self) -> list[Path]:
        """我们的补丁产物目录（在发布目录与已下线目录里找）。"""
        return [self.our_patch_root, self.superseded_patch_root]

    # ------------------------------------------------------------ 文件清单

    def listing(self, archive: ClientArchive) -> dict[str, str]:
        """档案内文件清单：归一化路径 → 原始路径。

        结果按（档案 mtime/体积）缓存到 workspace/client-state/listings，
        避免每次构建都重新列举上百 MB 的档案。
        """
        cached = self._listings.get(archive.path)
        if cached is not None:
            return cached
        stat = archive.path.stat()
        cache_file = LISTING_CACHE_DIR / f"{archive.label}-{stat.st_mtime_ns}-{stat.st_size}.txt"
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
        reference: TableIdentity | None = None,
        scope: str = "publisher",
    ) -> ResolvedFile | None:
        """解析客户端当前生效的某张 DBC 表。

        按加载顺序逆序遍历档案，任一形态命中即生效；同档案内路径形态优先。

        Args:
            table_name: 逻辑表名（如 ``Item.dbc``）。
            reference: 参照表（我们自己维护的那张）的身份。数字形态的文件名
                不含表名，只有拿参照表才能认出哪个数字文件是这张表；缺省时
                只能解析路径形态。
            scope: ``publisher`` 只看发行方档案（补丁合并基线）；
                ``all`` 含我们自己的补丁。

        Returns:
            生效来源；客户端没有该表时返回 None。
        """
        copies = self.resolve_dbc_copies(table_name, reference=reference, scope=scope)
        return copies[0] if copies else None

    def resolve_dbc_copies(
        self,
        table_name: str,
        *,
        reference: TableIdentity | None = None,
        scope: str = "publisher",
    ) -> list[ResolvedFile]:
        """列出客户端各档案里这张表的**全部**副本，按优先级从高到低。

        第一个是当前生效的那份（同档案内路径形态优先）。其余是会被它盖住的
        旧副本——补丁合并要把它们一并并进来：玩家删掉某个补丁后生效的就会
        变成旧副本，我们发布的表少了那些行，客户端就会掉内容。

        Args:
            table_name: 逻辑表名（如 ``Item.dbc``）。
            reference: 我们自己维护的那张表的身份。数字形态的文件名不含表名，
                需要参照物才能认出哪个数字文件是这张表。
            scope: ``publisher`` 只看发行方档案；``all`` 含我们自己的补丁。

        Returns:
            副本列表（生效的那份在最前）。
        """
        path_form = normalize_path(f"DBFilesClient\\{table_name}")
        archives = list(self._scoped_archives(scope))
        path_originals: dict[Path, str] = {}
        for archive in archives:
            original = self.listing(archive).get(path_form)
            if original is not None:
                path_originals[archive.path] = original
        # 数字形态的参照物：我们自己那张表 + 客户端自己的路径形态副本。
        # 客户端自己那张尤其重要——它不会随我们的坐骑行一起变胖，拿它当参照物
        # 才不会因为我们的表长大一点就认不出客户端的副本。
        references: list[TableIdentity] = []
        if reference is not None:
            references.append(reference)
        for archive in reversed(archives):
            original = path_originals.get(archive.path)
            if original is None:
                continue
            identity = self._copy_identity(ResolvedFile(archive, original, "path"))
            if identity is not None:
                references.append(identity)
        copies: list[ResolvedFile] = []
        for archive in reversed(archives):
            original = path_originals.get(archive.path)
            if original is not None:
                copies.append(ResolvedFile(archive, original, "path"))
            for numeric in self._match_numeric(archive, references):
                copies.append(ResolvedFile(archive, numeric, "numeric"))
        return copies

    def _scoped_archives(self, scope: str) -> list[ClientArchive]:
        """按 scope 过滤档案列表。"""
        archives = self.archives()
        if scope == "publisher":
            return [a for a in archives if a.role is not ArchiveRole.OURS]
        return archives

    # ------------------------------------------------- 数字形态 → 表名识别

    def _numeric_identities(self, archive: ClientArchive) -> dict[str, TableIdentity]:
        """档案内数字形态 DBC 的身份（按档案缓存）。

        识别依据只有「这张表在我们手里是什么样」：结构 + ID 集合。参照物是
        我们自己维护的那张表——同一张表两边 ID 相同，别的表几乎不重合。
        """
        cached = self._numeric_tables.get(archive.path)
        if cached is not None:
            return cached
        identities: dict[str, TableIdentity] = {}
        for normalized, original in self.listing(archive).items():
            if not NUMERIC_DBC_RE.match(normalized):
                continue
            identity = table_identity(self.read_archive_file(archive.path, original))
            if identity is not None:
                identities[normalized] = identity
        self._numeric_tables[archive.path] = identities
        return identities

    def _match_numeric(
        self, archive: ClientArchive, references: Sequence[TableIdentity]
    ) -> list[str]:
        """在档案里认出参照物的数字形态副本；认不出返回空列表（不猜别的表）。

        认定门槛是**双向** ID 重合 + 字段布局一致：候选必须与参照物是同一张表的
        同一批 ID、同一套字段。单边覆盖率会被小参照物骗过去（见 :func:`id_overlap`）；
        布局一致这条把几小表（字段数相同、ID 都是 1..13）的争抢收敛成唯一。
        ID 空间相同但布局不同说明不是同一张表的同一版本：合并用不了（merge 会按
        布局跳过），但要报出来——客户端的表升过级而我们没跟上时不能闷声。
        """
        if not references:
            return []
        hits: list[tuple[float, str]] = []
        for normalized, identity in self._numeric_identities(archive).items():
            same_shape = [ref for ref in references if ref.shape == identity.shape]
            best = max((id_overlap(identity.ids, ref.ids) for ref in same_shape), default=0.0)
            if best >= NUMERIC_ID_OVERLAP_MIN:
                hits.append((best, normalized))
            elif any(
                id_overlap(identity.ids, ref.ids) >= NUMERIC_ID_OVERLAP_MIN for ref in references
            ):
                logger.warning(
                    "档案 %s 的 %s 与参照物 ID 空间相同但字段布局不同（%s），未并入",
                    archive.label,
                    normalized,
                    identity.shape,
                )
        if len(hits) > 1:
            logger.warning(
                "档案 %s 里有多个数字形态文件都像参照表：%s",
                archive.label,
                ", ".join(sorted(name for _, name in hits)),
            )
        listing = self.listing(archive)
        return [listing[normalized] for _, normalized in sorted(hits, reverse=True)]

    def _copy_identity(self, resolved: ResolvedFile) -> TableIdentity | None:
        """副本的身份（结构 + ID 集合）；读不出或不是 WDBC 返回 None。"""
        key = (resolved.archive.path, resolved.inner_path)
        if key not in self._identities:
            try:
                data = self.read_archive_file(resolved.archive.path, resolved.inner_path)
            except ClientStateError as exc:
                logger.warning("读取副本失败，跳过：%s", exc)
                self._identities[key] = None
            else:
                self._identities[key] = table_identity(data)
        return self._identities[key]

    # ------------------------------------------------------------ 文件读取

    def read_archive_file(self, archive_path: Path, inner_path: str) -> bytes:
        """读取档案内文件的原始字节（经 mpqcli read）。"""
        return mpq_read(archive_path, inner_path)

    def extract_table(self, resolved: ResolvedFile, name: str | None = None) -> Path:
        """把客户端生效的表落到本地缓存目录，返回可读文件路径。

        Args:
            resolved: 已解析的生效文件。
            name: 落盘文件名（逻辑表名）；缺省用档案内原名。数字形态的
                文件名不含表名，落盘时必须给逻辑表名，否则 wow-dbc-tool
                按文件名查 schema 会失败。
        """
        target = TABLE_CACHE_DIR / resolved.archive.label / (name or Path(resolved.inner_path).name)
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
            "client_dir": str(self.client_dir),
            "locale": self.locale,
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
    if len(data) < 20 or data[:4] != b"WDBC":
        return None
    record_count, field_count, record_size, _ = struct.unpack_from("<4I", data, 4)
    return record_count, field_count, record_size


def dbc_ids(data: bytes) -> set[int]:
    """读取 WDBC 全部记录的 ID 列（第 0 字段）。"""
    if len(data) < 20 or data[:4] != b"WDBC":
        return set()
    record_count, _field_count, record_size, _ = struct.unpack_from("<4I", data, 4)
    ids: set[int] = set()
    for index in range(record_count):
        offset = 20 + index * record_size
        if offset + 4 > len(data):
            break
        ids.add(struct.unpack_from("<I", data, offset)[0])
    return ids


def table_identity(data: bytes) -> TableIdentity | None:
    """从 WDBC 字节读取表的身份（结构 + ID 集合）；非 WDBC 返回 None。"""
    shape = dbc_shape(data)
    if shape is None:
        return None
    _, field_count, record_size = shape
    return TableIdentity(shape=(field_count, record_size), ids=frozenset(dbc_ids(data)))


def id_overlap(left: frozenset[int], right: frozenset[int]) -> float:
    """两个 ID 集合的双向重合度：交集占较大一边的比例。

    只看单边覆盖率会被小参照物骗过去：参照表只有 9 行时，任何包含这 9 个
    ID 的大表都能拿到 100% 覆盖率。双向重合要求两边的 ID 集合基本是同一批，
    小的套在大的里面（我们 9 行的表 ⊂ 发行方 29070 行的表）会得 0。
    """
    larger = max(len(left), len(right))
    if not larger:
        return 0.0
    return len(left & right) / larger


def dbc_row_digests(data: bytes) -> dict[int, bytes]:
    """每行记录的 8 字节摘要（ID → 摘要），用于比对同 ID 行的内容。

    只留摘要不留整行：Spell.dbc 有 5 万行、每行 936 字节，整行留着太占内存。
    """
    if len(data) < 20 or data[:4] != b"WDBC":
        return {}
    record_count, _field_count, record_size, _ = struct.unpack_from("<4I", data, 4)
    digests: dict[int, bytes] = {}
    for index in range(record_count):
        offset = 20 + index * record_size
        if offset + record_size > len(data):
            break
        rid = struct.unpack_from("<I", data, offset)[0]
        digests[rid] = hashlib.blake2b(data[offset : offset + record_size], digest_size=8).digest()
    return digests


def read_table_identity(path: Path) -> TableIdentity | None:
    """读取本地表的身份；文件不可读或不是 WDBC 时返回 None。"""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    return table_identity(data)


_state: ClientState | None = None


def get_client_state() -> ClientState:
    """进程级客户端状态（单例）。"""
    global _state
    if _state is None:
        _state = ClientState()
    return _state


def reset_client_state() -> None:
    """重置单例（配置变更或测试用）。"""
    global _state
    _state = None
