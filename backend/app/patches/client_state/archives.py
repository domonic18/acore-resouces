"""客户端档案链的数据结构与 mpqcli 底层访问：角色、档案项、路径归一、列举与读取。"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from app.core import paths
from app.core.errors import AppError

# 正式补丁基线快照：publish 成功时滚动更新（补丁本体 + 元数据）。
# dist 批次可能被下线删除（复用槽位流程先删后发），快照保证删除后
# 行保全校验与补丁合并仍有客户端基线可依。
BASELINE_MPQ_NAME = "baseline.mpq"
BASELINE_META_NAME = "baseline.json"

MPQCLI_TIMEOUT = 300


class ClientStateError(AppError):
    """客户端状态读取失败。"""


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
            [str(paths.mpqcli_path()), "list", str(archive_path)],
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
            [str(paths.mpqcli_path()), "read", inner_path, str(archive_path)],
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
