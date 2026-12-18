"""发布落盘后的收尾：校验和、dist manifest 基线快照滚动、任务 applied 回写。

三件事都只在 MPQ 已移入 dist 之后发生，且失败都只降级不回滚——MPQ 到位
即发布成立，收尾做不成由下次校验（退回 dist 现存批次）或界面刷新兜底。
"""

from __future__ import annotations

import hashlib
import logging
import shutil
from pathlib import Path

from app.core import paths
from app.core.json_io import save_json
from app.core.path_display import project_rel
from app.patches import exporter
from app.patches.client_state.archives import BASELINE_META_NAME, BASELINE_MPQ_NAME

logger = logging.getLogger(__name__)

_HASH_CHUNK = 1024 * 1024


def digest_file(path: Path) -> tuple[str, str]:
    """一次遍历同时计算 (sha256, md5)。"""
    sha = hashlib.sha256()
    md5 = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(_HASH_CHUNK), b""):
            sha.update(chunk)
            md5.update(chunk)
    return sha.hexdigest(), md5.hexdigest()


def roll_baseline_snapshot(mpq_target: Path, number: int) -> None:
    """发布成功后滚动正式补丁基线快照。

    行保全校验与下一轮构建 DBC 合并的客户端基线不依赖挂载卷：快照
    （baseline.mpq + baseline.json）在 dist 批次被下线删除后仍在。
    复制失败只降级（下次校验退回 dist 现存批次），不阻断发布。
    """
    baseline = paths.baseline_dir()
    try:
        baseline.mkdir(parents=True, exist_ok=True)
        shutil.copy2(mpq_target, baseline / BASELINE_MPQ_NAME)
        save_json(
            baseline / BASELINE_META_NAME,
            {"patch_file": mpq_target.name, "patch_number": number},
        )
    except OSError as exc:
        logger.warning("基线快照滚动失败（校验将退回 dist 现存批次）：%s", exc)


def mark_batch_jobs_applied(
    batch_name: str,
    job_ids: list[str],
    mpq_target: Path | None = None,
) -> None:
    """把该批次内的补丁任务标记为 applied，并更新产物路径登记。

    没有这一步，任务的 status 永远停在 generated，界面无法区分
    「构建完成」与「已经发布上线」。

    还要更新 artifacts.output.mpq：发布是**移动**语义，MPQ 从
    workspace/mpq/<批次>/patch-mounts.mpq 变成
    workspace/dist/<批次>/patch-zhCN-<N>.mpq，登记不更新的话
    产物清单里的链接会指向一个已不存在的路径。
    """
    if not job_ids:
        return

    new_mpq = project_rel(mpq_target) if mpq_target is not None else None

    for job_id in job_ids:
        try:
            if new_mpq:
                manifest = exporter.get_patch_job(job_id)
                if manifest is not None:
                    output = dict(manifest.artifacts.output)
                    output["mpq"] = new_mpq
                    exporter.update_patch_job_status(
                        job_id,
                        "applied",
                        summary=f"已发布批次 {batch_name}",
                        output_artifacts=output,
                    )
                    continue
            exporter.update_patch_job_status(job_id, "applied", summary=f"已发布批次 {batch_name}")
        except Exception as exc:
            logger.warning("任务 %s 标记为 applied 失败：%s", job_id, exc)
