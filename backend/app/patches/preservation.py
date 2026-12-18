"""发布前行保全校验：补丁里的表必须覆盖客户端当前生效的全部行。"""

from __future__ import annotations

import logging
from pathlib import Path

from app.patches import client_state, dbc_merge
from app.patches.errors import PatchPublisherError
from app.patches.store import load_batch_manifest

logger = logging.getLogger(__name__)

_DBC_DIR_PREFIX = "dbfilesclient/"


def _shipped_tables(batch_dir: Path) -> list[str] | None:
    """从构建 manifest 取补丁里的 DBFilesClient 表名清单。

    混淆包剥除 (listfile) 后无法从 MPQ 清单枚举表名，行保全校验需要这份
    显式清单；manifest 缺失或不可解析时返回 None（退回按清单自动发现）。
    """
    data = load_batch_manifest(batch_dir)
    tables = sorted(
        {
            str(entry.get("path", "")).split("/", 1)[1]
            for entry in data.files
            if str(entry.get("path", "")).lower().startswith(_DBC_DIR_PREFIX)
        }
    )
    return tables or None


def check_client_preservation(
    batch_dir: Path,
    *,
    allow_missing_client_state: bool = False,
) -> list[str]:
    """发布前校验：补丁里的表必须是客户端生效表的超集。

    MPQ 的 DBC 是整文件覆盖：补丁里的表少了客户端已有的行，客户端就会
    「丢内容」（2026-11-29 远征补给包 90007 图标消失即此因）。这里是出包
    的最后一道闸——校验不通过就不许发布。

    Args:
        batch_dir: 构建侧批次目录。
        allow_missing_client_state: 发行方基线不可用时是否放行。

    Returns:
        问题描述列表（空列表表示通过）。

    Raises:
        PatchPublisherError: 校验不通过，或客户端状态不可用且未放行。
    """
    state = client_state.get_client_state()
    if not state.available and not state.has_baseline():
        message = (
            "发行方基线不可用（workspace/patch5-baseline/patch-zhCN-5.mpq 缺失）"
            "且没有正式补丁基线（workspace/baseline 快照与 dist 现存批次均为空），"
            "无法校验补丁是否让客户端丢失内容。"
        )
        if allow_missing_client_state:
            logger.warning("%s 已按 --allow-missing-client-state 放行。", message)
            return []
        raise PatchPublisherError(
            f"{message}请补齐 patch-5 基线后重试，或显式加 --allow-missing-client-state 放行。"
        )

    mpq = next(batch_dir.glob("patch-*.mpq"), None)
    if mpq is None:
        return []
    # --release 修剪掉的非阵容行仍在客户端现行补丁里：不按 manifest 登记为退役，
    # 校验会把刚剪掉的行误报成「补丁丢行」。退役集合显式传给本次校验，不设全局状态。
    retired = dbc_merge.RetiredRows.load(auto=load_batch_manifest(batch_dir).retired_auto)
    try:
        problems = dbc_merge.verify_mpq_preserves_client_rows(
            mpq, state, tables=_shipped_tables(batch_dir), retired=retired
        )
    except client_state.ClientStateError as exc:
        raise PatchPublisherError(f"无法读取补丁内容，无法校验行保全：{exc}") from exc
    except dbc_merge.DbcMergeError as exc:
        raise PatchPublisherError(f"行保全校验无法进行：{exc}") from exc
    if problems:
        raise PatchPublisherError(
            "补丁会让客户端丢失内容，已阻止发布：\n"
            + "\n".join(f"  - {problem}" for problem in problems)
        )
    return problems
