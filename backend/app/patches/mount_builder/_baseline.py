"""patch-5 全量内容基线进包。

patch-zhCN-5 是 1 年前自制的 MCC 全量内容包（29441 文件约 1GB：发行方图标
库、历史坐骑资产、Map/CurrencyTypes 等 18 张 DBC）。每次发版在它基础上打包：
整包解进 staging 底层，管线文件（DBC 合并结果 / 图标 / 资产闭包）按同路径
覆盖——产物以同名 5 号发布覆盖玩家手动安装的旧 5 号，单补丁自足不丢内容。

与打包配套，patch-5 还以发行方档案身份（PUBLISHER 槽位 5）注册进
client_state（见 ``client_state.get_client_state``）：我们的正式补丁同为 5 号，
角色组 OURS 压过 PUBLISHER，但重合表仍须经 dbc_merge 并入它的独有行
（Spell 80267 / CMD 104267 / CDI 140267 等），整表覆盖不删内容。
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Any

from app.core import paths
from app.core.config import settings
from app.dbc.constants import DBC_ARCHIVE_DIR
from app.patches.client_state import MPQCLI_TIMEOUT
from app.patches.errors import MountPatchBuilderError

# MPQ 内部文件不进补丁：mpqcli create 会生成自己的清单/属性文件。
_MPQ_INTERNAL_FILES = ("(listfile)", "(attributes)")


def stage_patch5_baseline(staging: Path) -> dict[str, Any]:
    """把 patch-5 基线整包解进 staging 底层。

    基线补丁是发版的必选输入（产物 ⊇ 旧 patch-5 约定），缺失直接报错而不
    静默跳过——产物同名覆盖玩家的旧 5 号，少了基线就丢一整年的历史内容。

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
        subprocess.run(
            [
                str(paths.mpqcli_path()),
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
    dbc_dir = staging / DBC_ARCHIVE_DIR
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
