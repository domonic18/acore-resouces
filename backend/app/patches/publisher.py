"""MPQ 补丁发布服务。

扫描 `workspace/mpq/` 下的批次构建结果，将未发布的批次移动到
`workspace/dist/{batch_name}/` 下，并将 MPQ 文件重命名为魔兽世界客户端
补丁命名方式 `patch-zhCN-{number}.mpq`。

编号策略（2026-12-29 改定）：正式补丁统一 5 号，同名覆盖玩家手动安装的旧 5 号
（产物已含其全部内容）；6–9 硬拒绝——玩家自装高号补丁（反和谐等）各自占号，
我们多占一个号玩家就得改自己的补丁序号，且发过高号后 5 号更新永远不生效。
编号不再自动续接：dist 里编号 ≥ 目标编号的现存批次
先归档到 `workspace/dist-superseded/{batch}/`（同卷重命名，不删），再以目标
编号发布；归档的留存数由 ``patch clean`` 执行。一次只发布一个批次：
`workspace/mpq/` 下有多个未发布批次而不指定 `--batch` 时直接拒绝，避免把
调试过程中的历史批次连号发出去。

批次身份（docs/arch/06）：只有 ``patch build --release`` 产出的 production
批次可发布；调试构建（``mode=staging``）与分层上线前的历史批次（无 mode）
一律拒绝——显式 ``--batch`` 选中即报错，未指定时只在 production 批次里挑选。
YAML 状态是唯一的发布门，调试批次绕过 ``--release`` 发出去等于绕过这道门。

混淆同样是发布门：正式补丁默认 ``basic``（``--release`` 缺省），玩家不能用
MPQ 工具枚举出补丁里的自定义表与模型；manifest 登记为未混淆的 production
批次一律拒绝，确需发未混淆包必须显式 ``--allow-unobfuscated``。

发布为移动语义：`.mpq` 大文件移动（不重复占用磁盘），`manifest.json`、
`readme.txt`、`listfile.txt`、`changelog.md` 等元数据随发布复制到 dist
（MPQ 查看器依赖 manifest 提供混淆等级与文件清单、changelog 提供变更
日志浏览）；发布成功后清理构建侧批次目录。

伴生模块：旧批次归档与失败回滚在 ``superseded``，发布前行保全校验在
``preservation``，落盘后的收尾（校验和、基线快照、任务 applied 回写）在
``publish_baseline``。
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any

from app.core import paths
from app.core.path_display import project_rel
from app.patches.constants import MAX_LOADABLE_PATCH_NUMBER, PRODUCTION_PATCH_NUMBER
from app.patches.errors import PatchPublisherError
from app.patches.lineup import batch_mode, batch_obfuscation
from app.patches.preservation import check_client_preservation
from app.patches.publish_baseline import (
    digest_file,
    mark_batch_jobs_applied,
    roll_baseline_snapshot,
)
from app.patches.store import PatchStoreError, load_batch_manifest
from app.patches.superseded import archive_superseded, rollback_publish, superseded_conflicts

logger = logging.getLogger(__name__)

# 随发布复制到 dist 的元数据文件（MPQ 查看器枚举/混淆等级依赖 manifest）
METADATA_FILES = ("manifest.json", "readme.txt", "listfile.txt", "changelog.md")


def collect_source_batches() -> list[Path]:
    """收集 workspace/mpq/ 下包含 patch-*.mpq 的批次目录（按批次名升序）。"""
    return [d for d in paths.batch_dirs(paths.mpq_dir()) if paths.batch_has_mpq(d)]


def is_batch_published(batch_dir: Path, dist_dir: Path) -> bool:
    """检查该批次是否已经在 dist 中发布（dist 侧含 patch-zhCN-*.mpq）。"""
    target_dir = dist_dir / batch_dir.name
    return paths.batch_has_mpq(target_dir, paths.PUBLISHED_PATCH_GLOB)


def publish_batch(batch_dir: Path, dist_dir: Path, number: int) -> Path:
    """发布单个批次到分发目录（移动语义），返回发布后的 MPQ 路径。

    元数据先复制、MPQ 后移动：中途失败时 dist 侧不完整（is_batch_published
    判定未发布），重跑发布可自愈；全部成功后清理构建侧批次目录。

    Args:
        batch_dir: workspace/mpq/ 下的批次目录。
        dist_dir: workspace/dist/ 分发目录。
        number: 分配的 patch-zhCN 编号。

    Returns:
        发布后的 MPQ 路径。

    Raises:
        PatchPublisherError: 批次中没有 MPQ 文件。
    """
    mpq_sources = list(batch_dir.glob(paths.BUILD_PATCH_GLOB))
    if not mpq_sources:
        raise PatchPublisherError(f"批次 {batch_dir.name} 中没有找到 MPQ 文件")

    target_dir = dist_dir / batch_dir.name
    target_dir.mkdir(parents=True, exist_ok=True)

    for name in METADATA_FILES:
        source = batch_dir / name
        if source.is_file():
            shutil.copy2(source, target_dir / name)

    mpq_source = mpq_sources[0]
    mpq_target = target_dir / f"{paths.PUBLISHED_PATCH_PREFIX}{number}.mpq"
    patch_sha256, patch_md5 = digest_file(mpq_source)
    shutil.move(str(mpq_source), str(mpq_target))

    _write_release_info(target_dir, mpq_target, patch_sha256, patch_md5, number)

    # 批次目录马上要被清掉，先把任务清单读出来
    batch_job_ids = load_batch_manifest(batch_dir).jobs

    roll_baseline_snapshot(mpq_target, number)

    try:
        shutil.rmtree(batch_dir)
    except OSError as exc:
        logger.warning("发布成功但清理构建目录失败（可稍后用 workspace 清理移除）：%s", exc)

    mark_batch_jobs_applied(
        batch_name=batch_dir.name,
        job_ids=batch_job_ids,
        mpq_target=mpq_target,
    )
    return mpq_target


def _write_release_info(
    target_dir: Path,
    mpq_target: Path,
    patch_sha256: str,
    patch_md5: str,
    number: int,
) -> None:
    """回写发布信息到 dist 侧 manifest：序号/文件名/大小/校验和。

    供 MPQ 查看器与玩家下载页直接消费；失败只告警（manifest 可能缺失或
    损坏，不应让已移动到位的 MPQ 回滚）。``target_dir`` 即 dist 侧批次目录。
    """
    try:
        target_manifest = load_batch_manifest(target_dir, strict=True)
        target_manifest.data.update(
            {
                "patch_number": number,
                "patch_file": mpq_target.name,
                "patch_size_bytes": mpq_target.stat().st_size,
                "patch_sha256": patch_sha256,
                "patch_md5": patch_md5,
            }
        )
        target_manifest.save()
    except (OSError, PatchStoreError) as exc:
        logger.warning("批次 %s manifest 回写发布信息失败：%s", target_dir.name, exc)


def _staging_refused(batches: list[str]) -> PatchPublisherError:
    """调试批次（或无 mode 的历史批次）不可发布——必须走 ``--release`` 重建。"""
    return PatchPublisherError(
        "以下批次不是发布构建（mode=staging，或分层上线前无 mode 的历史批次），"
        "拒绝发布：" + ", ".join(batches) + "。调试补丁只供本地测试客户端；"
        "正式发布请先 patch build --release 重建发布批次，再 patch publish。"
    )


def _unobfuscated_refused(batch_dir: Path) -> PatchPublisherError:
    """未混淆的发布批次不可发布——正式补丁默认 basic 混淆。"""
    level = load_batch_manifest(batch_dir).get("obfuscation", "（缺失）")
    return PatchPublisherError(
        f"批次 {batch_dir.name} 未混淆（manifest obfuscation={level}），拒绝发布："
        "正式补丁默认 basic 混淆（剥除档案内 (listfile)/(attributes)），玩家不能"
        "用 MPQ 工具枚举补丁内容。请 patch build --release 重建（缺省即 basic）；"
        "确需发未混淆包加 --allow-unobfuscated。"
    )


def _validate_number(start_number: int) -> None:
    """补丁编号必须落在客户端加载名单内，且不得高于正式槽位。"""
    if not 1 <= start_number <= MAX_LOADABLE_PATCH_NUMBER:
        raise ValueError(
            f"补丁编号 {start_number} 超出 3.3.5 客户端加载名单范围 "
            f"1-{MAX_LOADABLE_PATCH_NUMBER}（更大编号客户端静默不加载）。"
        )
    if start_number > PRODUCTION_PATCH_NUMBER:
        raise ValueError(
            f"补丁编号 {start_number} 被拒绝：正式补丁只占 {PRODUCTION_PATCH_NUMBER} 号槽位，"
            f"严禁 {PRODUCTION_PATCH_NUMBER + 1}-{MAX_LOADABLE_PATCH_NUMBER} 号"
            "——客户端按编号大覆盖小，发过高号后 "
            f"{PRODUCTION_PATCH_NUMBER} 号更新永远不生效，"
            "且玩家自装的高号补丁会与之冲突。"
        )


def _select_batches(batches: list[Path], batch_ids: list[str] | None) -> list[Path]:
    """挑出候选批次：指定 ``--batch`` 时按名选中（调试批次即拒绝），否则只留 production。"""
    if not batch_ids:
        production = [b for b in batches if batch_mode(b) == "production"]
        if batches and not production:
            raise _staging_refused([b.name for b in batches])
        return production
    wanted = set(batch_ids)
    available = {b.name for b in batches}
    missing = sorted(wanted - available)
    if missing:
        raise PatchPublisherError(
            f"指定的批次不存在：{', '.join(missing)}。"
            f"workspace/mpq/ 下可用批次：{', '.join(sorted(available)) or '（无）'}"
        )
    batches = [b for b in batches if b.name in wanted]
    staging = [b.name for b in batches if batch_mode(b) != "production"]
    if staging:
        raise _staging_refused(staging)
    return batches


def _split_pending(batches: list[Path]) -> tuple[list[Path], list[str]]:
    """把候选批次分成（待发布, 已发布而跳过的批次名）。"""
    pending: list[Path] = []
    skipped: list[str] = []
    for batch_dir in batches:
        if is_batch_published(batch_dir, paths.dist_dir()):
            skipped.append(batch_dir.name)
        else:
            pending.append(batch_dir)
    return pending, skipped


def _preview_entry(batch_dir: Path, mpq_target: Path, number: int) -> dict[str, Any]:
    """单条发布预览（干跑与实发共用同一形状）。"""
    return {
        "batch": batch_dir.name,
        "path": project_rel(mpq_target),
        "patch_number": number,
    }


def _result(
    published: list[dict[str, Any]],
    skipped: list[str],
    archived: list[str],
    preview: list[dict[str, Any]],
    number: int,
) -> dict[str, Any]:
    """发布结果字典。

    字段集必须与正常路径一致——前端按固定形状读取，缺字段会崩
    （next_number = 本次使用的编号：槽位复用，下次发布仍用它）。
    """
    return {
        "published": published,
        "skipped": skipped,
        "archived": archived,
        "preview": preview,
        "next_number": number,
    }


def _log_dry_run(to_archive: list[str], batch_dir: Path, mpq_target: Path) -> None:
    """干跑日志：如实回报「将要发布什么」，否则前端只能显示「没有找到可发布的批次」，把预览误报成失败。"""
    for name in to_archive:
        logger.info("[干跑] 将归档旧批次: %s -> dist-superseded/", name)
    logger.info("[干跑] 将发布: %s -> %s", batch_dir.name, mpq_target)
    logger.info("干跑完成，未执行任何发布。")


def publish_patches(
    start_number: int = PRODUCTION_PATCH_NUMBER,
    dry_run: bool = False,
    batch_ids: list[str] | None = None,
    allow_missing_client_state: bool = False,
    allow_unobfuscated: bool = False,
) -> dict[str, Any]:
    """发布 MPQ 补丁到分发目录（单批次、固定编号）。

    Args:
        start_number: 补丁编号（缺省 5，正式补丁统一 5 号、同名覆盖旧 5；6–9
            硬拒绝）。dist 里编号 ≥ 该值的现存批次先归档到 dist-superseded，再以
            该编号发布。
        dry_run: 为 True 时只预览（含将要归档的旧批次），不执行。
        batch_ids: 指定要发布的批次；未发布批次多于一个时必须指定。
            选中的批次必须是 production 构建，调试批次直接拒绝。
        allow_missing_client_state: 发行方基线不可用时是否跳过行保全校验
            （默认否——校验不通过就不许出包）。
        allow_unobfuscated: 选中的批次未混淆（manifest obfuscation != basic）
            时是否放行（默认否——正式补丁默认混淆）。

    Returns:
        包含 published, skipped, archived, preview, next_number 的字典
        （next_number = 本次使用的编号：槽位复用，下次发布仍用它）。

    Raises:
        ValueError: 编号超出 1..9（3.3.5 客户端加载名单范围），或高于正式
            槽位 5 号（6–9 一律拒绝）。
        PatchPublisherError: 选中调试批次、只有调试批次、待发布批次多于一个、
            批次未混淆，或归档/发布失败。
    """
    _validate_number(start_number)
    batches = _select_batches(collect_source_batches(), batch_ids)
    pending, skipped = _split_pending(batches)
    if not pending:
        logger.info("workspace/mpq/ 中没有可发布的批次。")
        return _result([], skipped, [], [], start_number)
    if len(pending) > 1:
        raise PatchPublisherError(
            "待发布批次多于一个："
            + ", ".join(b.name for b in pending)
            + "。请用 --batch 指定要发布的批次（调试过程中的历史批次用 patch clean 清理）。"
        )
    batch_dir = pending[0]
    if batch_obfuscation(batch_dir) != "basic" and not allow_unobfuscated:
        raise _unobfuscated_refused(batch_dir)

    published_name = f"{paths.PUBLISHED_PATCH_PREFIX}{start_number}.mpq"
    mpq_target = paths.dist_dir() / batch_dir.name / published_name
    preview = [_preview_entry(batch_dir, mpq_target, start_number)]
    to_archive = [b.name for b in superseded_conflicts(paths.dist_dir(), start_number)]
    if dry_run:
        _log_dry_run(to_archive, batch_dir, mpq_target)
        return _result([], skipped, to_archive, preview, start_number)

    # 行保全校验先于归档：校验不过时 dist 里的现行版本原样不动
    check_client_preservation(batch_dir, allow_missing_client_state=allow_missing_client_state)
    archived = archive_superseded(paths.dist_dir(), paths.dist_superseded_dir(), start_number)
    for name in archived:
        logger.info("已归档旧批次: %s -> dist-superseded/", name)
    try:
        mpq_target = publish_batch(batch_dir, paths.dist_dir(), start_number)
    except Exception:
        # 归档已生效而发布失败：玩家侧会短暂没有可下载的补丁，必须复原 dist
        rollback_publish(batch_dir.name, archived)
        raise
    published = [{"batch": batch_dir.name, "path": str(mpq_target)}]
    logger.info("已发布: %s -> %s", batch_dir.name, project_rel(mpq_target))
    if skipped:
        logger.info("已跳过（已发布）: %s", ", ".join(skipped))
    logger.info("共发布 1 个批次。发布即上架，玩家可在「补丁下载」页获取。")
    return _result(published, skipped, archived, preview, start_number)
