"""patch-5 全量内容基线进包。

patch-zhCN-5 是 1 年前自制的 MCC 全量内容包（29441 文件约 1GB：发行方图标
库、历史坐骑资产、Map/CurrencyTypes 等 18 张 DBC）。自 patch-6 起每次发版在
它基础上打包：整包解进 staging 底层，管线文件（DBC 合并结果 / 图标 / 资产
闭包）按同路径覆盖——产物单补丁自足，玩家可删掉 patch-5 只留最新补丁。

与打包配套，patch-5 还以发行方档案身份（PUBLISHER 槽位 5）注册进
client_state（见 ``client_state.get_client_state``）：我们发布的重合表经
dbc_merge 并入它的独有行（Spell 80267 / CMD 104267 / CDI 140267 等），整表
覆盖不删内容。
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.services import patch_paths
from app.services.client_state import MPQCLI_TIMEOUT
from app.services.patch_errors import MountPatchBuilderError

# MPQ 内部文件不进补丁：mpqcli create 会生成自己的清单/属性文件。
_MPQ_INTERNAL_FILES = ("(listfile)", "(attributes)")


def stage_patch5_baseline(staging: Path) -> dict[str, Any]:
    """把 patch-5 基线整包解进 staging 底层。

    基线补丁是发版的必选输入（patch-6 ⊇ patch-5 约定），缺失直接报错而不
    静默跳过——静默会让玩家删掉 patch-5 后丢一整年的历史内容。

    Returns:
        manifest 摘要：mpq 文件名、sha256、体积、解包文件数、随包 DBC 表清单。

    Raises:
        MountPatchBuilderError: 基线补丁不存在或解包失败。
    """
    mpq = settings.patch5_baseline_mpq
    if not mpq.is_file():
        raise MountPatchBuilderError(
            f"patch-5 基线补丁不存在：{mpq}——发版必须在 patch-5 基线上打包，"
            "请先放置 workspace/patch5-baseline/patch-zhCN-5.mpq"
        )
    try:
        subprocess.run(  # noqa: S603 - 固定二进制路径 + 参数化输出目录
            [
                str(patch_paths.mpqcli_path()),
                "extract",
                str(mpq),
                "--output",
                str(staging),
                "--keep",
            ],
            check=True,
            capture_output=True,
            timeout=max(MPQCLI_TIMEOUT, 600),
        )
    except subprocess.TimeoutExpired as exc:
        raise MountPatchBuilderError(f"patch-5 基线解包超时：{mpq}") from exc
    except (subprocess.CalledProcessError, OSError) as exc:
        detail = ""
        if isinstance(exc, subprocess.CalledProcessError):
            detail = (exc.stderr or b"").decode("utf-8", errors="replace").strip()[-200:]
        raise MountPatchBuilderError(f"patch-5 基线解包失败：{mpq}（{detail or exc}）") from exc
    for name in _MPQ_INTERNAL_FILES:
        internal = staging / name
        if internal.is_file():
            internal.unlink()
    return _summarize(mpq, staging)


def _summarize(mpq: Path, staging: Path) -> dict[str, Any]:
    """基线进包摘要（写 manifest 供审计）：文件数、随包 DBC 表、档案指纹。"""
    files = sum(1 for path in staging.rglob("*") if path.is_file())
    dbc_dir = staging / "DBFilesClient"
    tables: list[str] = []
    if dbc_dir.is_dir():
        tables = sorted(path.name for path in dbc_dir.iterdir() if path.suffix.lower() == ".dbc")
    digest = hashlib.sha256()
    with mpq.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return {
        "mpq": mpq.name,
        "path": str(mpq),
        "sha256": digest.hexdigest(),
        "size_bytes": mpq.stat().st_size,
        "files": files,
        "dbc_tables": tables,
    }
