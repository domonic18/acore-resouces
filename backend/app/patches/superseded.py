"""同号 / 高号旧批次归档：发布前移到 dist-superseded，发布失败时移回。"""

from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

from app.core import paths
from app.patches.errors import PatchPublisherError

logger = logging.getLogger(__name__)

# 归档留存份数（按批次名倒序），超出部分由 patch clean 清理。
SUPERSEDED_RETAIN = 2

_DIST_PATCH_NUMBER_RE = re.compile(rf"{re.escape(paths.PUBLISHED_PATCH_PREFIX)}(\d+)\.mpq$")


def dist_batch_number(batch_dir: Path) -> int | None:
    """Dist 批次目录的补丁编号（按 patch-zhCN-N.mpq 文件名识别；无则 None）。

    同目录残留多个编号时取最大——客户端高编号覆盖低编号，取最大才是
    「这个批次会不会压住新包」的真实答案。
    """
    numbers: list[int] = []
    for mpq in batch_dir.glob(paths.PUBLISHED_PATCH_GLOB):
        m = _DIST_PATCH_NUMBER_RE.search(mpq.name)
        if m:
            numbers.append(int(m.group(1)))
    return max(numbers) if numbers else None


def superseded_conflicts(dist_dir: Path, number: int) -> list[Path]:
    """Dist 里编号 ≥ number 的批次：发布前必须归档。

    客户端高编号后加载覆盖低编号——同号的旧批次会被新包覆盖同名文件，
    更高编号的旧批次会把新包整个压住；两种都不能留在 dist。
    """
    if not dist_dir.exists():
        return []
    return [
        batch_dir
        for batch_dir in sorted(dist_dir.iterdir())
        if batch_dir.is_dir() and (dist_batch_number(batch_dir) or 0) >= number
    ]


def archive_superseded(dist_dir: Path, archive_dir: Path, number: int) -> list[str]:
    """把 dist 里编号 ≥ number 的批次移到归档目录，返回归档的批次名。

    归档是同卷重命名（不复制大文件）、不删除。归档目录已有同名批次时
    整体拒绝（先校验再移动，避免移到一半才报错把 dist 清空）。

    Raises:
        PatchPublisherError: 归档目录已有同名批次。
    """
    conflicts = superseded_conflicts(dist_dir, number)
    for batch_dir in conflicts:
        if (archive_dir / batch_dir.name).exists():
            raise PatchPublisherError(
                f"归档目录已存在同名批次 {batch_dir.name}，请先手工处理后再发布。"
            )
    archived: list[str] = []
    for batch_dir in conflicts:
        archive_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(batch_dir), str(archive_dir / batch_dir.name))
        archived.append(batch_dir.name)
    return archived


def rollback_publish(batch_name: str, archived: list[str]) -> None:
    """发布中途失败时复原 dist：删掉半成品批次目录，把刚归档的旧批次移回。

    发布是「先归档旧版、再上架新版」，中途失败若不复原，玩家侧会短暂没有
    可下载的补丁。归档是同卷重命名，回滚成本极低。半成品目录只在还没搬进
    MPQ 时才删（搬进来之后不会再抛异常）。
    """
    partial = paths.dist_dir() / batch_name
    if partial.is_dir() and not paths.batch_has_mpq(partial, paths.PUBLISHED_PATCH_GLOB):
        shutil.rmtree(partial, ignore_errors=True)
    for name in archived:
        source = paths.dist_superseded_dir() / name
        if not source.exists():
            continue
        try:
            shutil.move(str(source), str(paths.dist_dir() / name))
        except OSError:
            logger.exception("回滚归档批次 %s 失败（需手工从 dist-superseded 移回 dist）", name)
