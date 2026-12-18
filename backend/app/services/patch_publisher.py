"""MPQ 补丁发布服务。

扫描 `workspace/mpq/` 下的批次构建结果，将未发布的批次移动到
`workspace/dist/{batch_name}/` 下，并将 MPQ 文件重命名为魔兽世界客户端
补丁命名方式 `patch-zhCN-{number}.mpq`。

编号策略（2026-12-13 定案）：正式补丁统一 6 号，严禁 7/8/9。编号不再自动
续接——客户端高编号后加载会压住低编号，dist 里编号 ≥ 目标编号的现存批次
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
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.services.patch_lineup import batch_mode, batch_obfuscation, load_batch_manifest

logger = logging.getLogger(__name__)

MPQ_DIR = settings.project_root / "workspace" / "mpq"
DIST_DIR = settings.project_root / "workspace" / "dist"
# 已归档的旧正式版：发布同编号新批次时从 dist 移到这里（回滚点），不删除。
DIST_SUPERSEDED_DIR = settings.project_root / "workspace" / "dist-superseded"
# 归档留存份数（按批次名倒序），超出部分由 patch clean 清理。
SUPERSEDED_RETAIN = 2
# 正式补丁基线快照目录：publish 成功时把补丁本体复制一份进来。
# dist 批次可被下线删除（复用槽位流程先删后发），快照保证行保全校验
# 与下一次构建的 DBC 合并始终有客户端基线可依。
BASELINE_DIR = settings.project_root / "workspace" / "baseline"
# 正式补丁统一编号（2026-12-13 定案）：5 号是我们 1 年前自制的旧补丁（玩家
# 客户端保留），6 号是唯一的正式槽位；7–9 虽在客户端加载名单内，但玩家残留的
# 高号包会压住后续重发的 6 号（「重下补丁仍崩」即此因），严禁再发。
DEFAULT_START_NUMBER = 6
_HASH_CHUNK = 1024 * 1024


def _digest_file(path: Path) -> tuple[str, str]:
    """一次遍历同时计算 (sha256, md5)。"""
    sha = hashlib.sha256()
    md5 = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(_HASH_CHUNK), b""):
            sha.update(chunk)
            md5.update(chunk)
    return sha.hexdigest(), md5.hexdigest()


class PatchPublisherError(Exception):
    """补丁发布过程中的通用错误。"""


def collect_source_batches() -> list[Path]:
    """收集 workspace/mpq/ 下包含 patch-*.mpq 的批次目录。"""
    if not MPQ_DIR.exists():
        return []

    batches: list[Path] = []
    for batch_dir in sorted(MPQ_DIR.iterdir()):
        if not batch_dir.is_dir():
            continue
        mpq_files = list(batch_dir.glob("patch-*.mpq"))
        if mpq_files:
            batches.append(batch_dir)
    return batches


def is_batch_published(batch_dir: Path, dist_dir: Path) -> bool:
    """检查该批次是否已经在 dist 中发布。"""
    target_dir = dist_dir / batch_dir.name
    return target_dir.exists() and any(target_dir.glob("patch-zhCN-*.mpq"))


# 随发布复制到 dist 的元数据文件（MPQ 查看器枚举/混淆等级依赖 manifest）
METADATA_FILES = ("manifest.json", "readme.txt", "listfile.txt", "changelog.md")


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
    mpq_sources = list(batch_dir.glob("patch-*.mpq"))
    if not mpq_sources:
        raise PatchPublisherError(f"批次 {batch_dir.name} 中没有找到 MPQ 文件")

    target_dir = dist_dir / batch_dir.name
    target_dir.mkdir(parents=True, exist_ok=True)

    for name in METADATA_FILES:
        source = batch_dir / name
        if source.is_file():
            shutil.copy2(source, target_dir / name)

    mpq_source = mpq_sources[0]
    mpq_target = target_dir / f"patch-zhCN-{number}.mpq"
    patch_sha256, patch_md5 = _digest_file(mpq_source)
    shutil.move(str(mpq_source), str(mpq_target))

    # 回写发布信息到 dist 侧 manifest：序号/文件名/大小/校验和，
    # 供 MPQ 查看器与玩家下载页直接消费
    target_manifest = target_dir / "manifest.json"
    if target_manifest.is_file():
        try:
            data = json.loads(target_manifest.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data["patch_number"] = number
                data["patch_file"] = mpq_target.name
                data["patch_size_bytes"] = mpq_target.stat().st_size
                data["patch_sha256"] = patch_sha256
                data["patch_md5"] = patch_md5
                target_manifest.write_text(
                    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
                )
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("批次 %s manifest 回写发布信息失败：%s", batch_dir.name, e)

    # 批次目录马上要被清掉，先把任务清单读出来
    batch_job_ids = _read_batch_job_ids(batch_dir / "manifest.json")

    _roll_baseline_snapshot(mpq_target, mpq_target.name, number)

    try:
        shutil.rmtree(batch_dir)
    except OSError as e:
        logger.warning("发布成功但清理构建目录失败（可稍后用 workspace 清理移除）：%s", e)

    _mark_batch_jobs_applied(
        batch_name=batch_dir.name,
        job_ids=batch_job_ids,
        mpq_target=mpq_target,
    )
    return mpq_target


def _roll_baseline_snapshot(mpq_target: Path, patch_file: str, number: int) -> None:
    """发布成功后滚动正式补丁基线快照。

    行保全校验与下一轮构建 DBC 合并的客户端基线不依赖挂载卷：快照
    （baseline.mpq + baseline.json）在 dist 批次被下线删除后仍在。
    复制失败只降级（下次校验退回 dist 现存批次），不阻断发布。
    """
    try:
        BASELINE_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(mpq_target, BASELINE_DIR / "baseline.mpq")
        (BASELINE_DIR / "baseline.json").write_text(
            json.dumps(
                {"patch_file": patch_file, "patch_number": number},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError as e:
        logger.warning("基线快照滚动失败（校验将退回 dist 现存批次）：%s", e)


def _read_batch_job_ids(manifest_path: Path) -> list[str]:
    """从批次 manifest 中读出该批次包含的任务 ID。"""
    if not manifest_path.is_file():
        return []
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        return []
    return [str(job_id) for job_id in jobs]


def _mark_batch_jobs_applied(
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
    from app.services.patch_exporter import get_patch_job, update_patch_job_status

    new_mpq = str(mpq_target.relative_to(settings.project_root)) if mpq_target is not None else None

    for job_id in job_ids:
        try:
            if new_mpq:
                manifest = get_patch_job(job_id)
                if manifest is not None:
                    output = dict(manifest.artifacts.output)
                    output["mpq"] = new_mpq
                    update_patch_job_status(
                        job_id,
                        "applied",
                        summary=f"已发布批次 {batch_name}",
                        output_artifacts=output,
                    )
                    continue
            update_patch_job_status(job_id, "applied", summary=f"已发布批次 {batch_name}")
        except Exception as e:  # noqa: BLE001 - 标记失败不应影响发布结果
            logger.warning("任务 %s 标记为 applied 失败：%s", job_id, e)


def dist_batch_number(batch_dir: Path) -> int | None:
    """dist 批次目录的补丁编号（按 patch-zhCN-N.mpq 文件名识别；无则 None）。

    同目录残留多个编号时取最大——客户端高编号覆盖低编号，取最大才是
    「这个批次会不会压住新包」的真实答案。
    """
    numbers: list[int] = []
    for mpq in batch_dir.glob("patch-zhCN-*.mpq"):
        m = re.search(r"patch-zhCN-(\d+)\.mpq$", mpq.name)
        if m:
            numbers.append(int(m.group(1)))
    return max(numbers) if numbers else None


def superseded_conflicts(dist_dir: Path, number: int) -> list[Path]:
    """dist 里编号 ≥ number 的批次：发布前必须归档。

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


def _rollback_publish(batch_name: str, archived: list[str]) -> None:
    """发布中途失败时复原 dist：删掉半成品批次目录，把刚归档的旧批次移回。

    发布是「先归档旧版、再上架新版」，中途失败若不复原，玩家侧会短暂没有
    可下载的补丁。归档是同卷重命名，回滚成本极低。半成品目录只在还没搬进
    MPQ 时才删（搬进来之后不会再抛异常）。
    """
    partial = DIST_DIR / batch_name
    if partial.is_dir() and not any(partial.glob("patch-zhCN-*.mpq")):
        shutil.rmtree(partial, ignore_errors=True)
    for name in archived:
        source = DIST_SUPERSEDED_DIR / name
        if not source.exists():
            continue
        try:
            shutil.move(str(source), str(DIST_DIR / name))
        except OSError as e:
            logger.error("回滚归档批次 %s 失败（需手工从 dist-superseded 移回 dist）：%s", name, e)


# Wow.exe 12340 的 MPQ 加载名单是硬编码白名单，patch-zhCN-10 起静默不加载
# （2026-11-24 雷龙事故、2026-11-25 载具座位事故两次实锤）→ 编号硬上限 9。
MAX_CLIENT_PATCH_NUMBER = 9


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


def _shipped_tables(batch_dir: Path) -> list[str] | None:
    """从构建 manifest 取补丁里的 DBFilesClient 表名清单。

    混淆包剥除 (listfile) 后无法从 MPQ 清单枚举表名，行保全校验需要这份
    显式清单；manifest 缺失或不可解析时返回 None（退回按清单自动发现）。
    """
    data = load_batch_manifest(batch_dir)
    tables = sorted(
        {
            entry["path"].split("/", 1)[1]
            for entry in data.get("files") or []
            if isinstance(entry, dict)
            and str(entry.get("path", "")).lower().startswith("dbfilesclient/")
        }
    )
    return tables or None


def _manifest_retired_auto(batch_dir: Path) -> dict[str, list[int]] | None:
    """构建 manifest 登记的自动退役集合（``--release`` 修剪掉的非阵容行）。"""
    retired = load_batch_manifest(batch_dir).get("retired_auto")
    if not isinstance(retired, dict):
        return None
    return {
        str(table): [int(item) for item in ids]
        for table, ids in retired.items()
        if isinstance(ids, list)
    }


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
    from app.services.client_state import ClientStateError, get_client_state
    from app.services.dbc_merge import (
        DbcMergeError,
        auto_retired_scope,
        verify_mpq_preserves_client_rows,
    )

    state = get_client_state()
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
    # 校验会把刚剪掉的行误报成「补丁丢行」；作用域退出即恢复，不污染后续校验。
    retired_auto = _manifest_retired_auto(batch_dir)
    try:
        with auto_retired_scope(retired_auto):
            problems = verify_mpq_preserves_client_rows(
                mpq, state, tables=_shipped_tables(batch_dir)
            )
    except ClientStateError as exc:
        raise PatchPublisherError(f"无法读取补丁内容，无法校验行保全：{exc}") from exc
    except DbcMergeError as exc:
        raise PatchPublisherError(f"行保全校验无法进行：{exc}") from exc
    if problems:
        raise PatchPublisherError(
            "补丁会让客户端丢失内容，已阻止发布：\n"
            + "\n".join(f"  - {problem}" for problem in problems)
        )
    return problems


def publish_patches(
    start_number: int = DEFAULT_START_NUMBER,
    dry_run: bool = False,
    batch_ids: list[str] | None = None,
    allow_missing_client_state: bool = False,
    allow_unobfuscated: bool = False,
) -> dict[str, Any]:
    """发布 MPQ 补丁到分发目录（单批次、固定编号）。

    Args:
        start_number: 补丁编号（缺省 6，正式补丁统一 6 号）。dist 里编号
            ≥ 该值的现存批次先归档到 dist-superseded，再以该编号发布。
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
        ValueError: 编号超出 1..9（3.3.5 客户端加载名单范围）。
        PatchPublisherError: 选中调试批次、只有调试批次、待发布批次多于一个、
            批次未混淆，或归档/发布失败。
    """
    if not 1 <= start_number <= MAX_CLIENT_PATCH_NUMBER:
        raise ValueError(
            f"补丁编号 {start_number} 超出 3.3.5 客户端加载名单范围 "
            f"1-{MAX_CLIENT_PATCH_NUMBER}（更大编号客户端静默不加载）。"
        )
    batches = collect_source_batches()
    if batch_ids:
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
    else:
        production = [b for b in batches if batch_mode(b) == "production"]
        if batches and not production:
            raise _staging_refused([b.name for b in batches])
        batches = production
    pending: list[Path] = []
    skipped: list[str] = []
    for batch_dir in batches:
        if is_batch_published(batch_dir, DIST_DIR):
            skipped.append(batch_dir.name)
        else:
            pending.append(batch_dir)

    if not pending:
        logger.info("workspace/mpq/ 中没有可发布的批次。")
        return {
            "published": [],
            "skipped": skipped,
            "archived": [],
            # 字段集必须与正常路径一致——前端按固定形状读取，缺字段会崩
            "preview": [],
            "next_number": start_number,
        }
    if len(pending) > 1:
        raise PatchPublisherError(
            "待发布批次多于一个："
            + ", ".join(b.name for b in pending)
            + "。请用 --batch 指定要发布的批次（调试过程中的历史批次用 patch clean 清理）。"
        )
    batch_dir = pending[0]
    if batch_obfuscation(batch_dir) != "basic" and not allow_unobfuscated:
        raise _unobfuscated_refused(batch_dir)
    mpq_target = DIST_DIR / batch_dir.name / f"patch-zhCN-{start_number}.mpq"
    preview = [
        {
            "batch": batch_dir.name,
            "path": str(mpq_target.relative_to(settings.project_root)),
            "patch_number": start_number,
        }
    ]
    to_archive = [b.name for b in superseded_conflicts(DIST_DIR, start_number)]

    if dry_run:
        for name in to_archive:
            logger.info("[干跑] 将归档旧批次: %s -> dist-superseded/", name)
        # 干跑也要如实回报「将要发布什么」——否则前端只能显示
        # 「没有找到可发布的批次」，把预览误报成失败。
        logger.info("[干跑] 将发布: %s -> %s", batch_dir.name, mpq_target)
        logger.info("干跑完成，未执行任何发布。")
        return {
            "published": [],
            "skipped": skipped,
            "archived": to_archive,
            "preview": preview,
            "next_number": start_number,
        }

    # 行保全校验先于归档：校验不过时 dist 里的现行版本原样不动
    check_client_preservation(batch_dir, allow_missing_client_state=allow_missing_client_state)
    archived = archive_superseded(DIST_DIR, DIST_SUPERSEDED_DIR, start_number)
    for name in archived:
        logger.info("已归档旧批次: %s -> dist-superseded/", name)
    try:
        mpq_target = publish_batch(batch_dir, DIST_DIR, start_number)
    except Exception:
        # 归档已生效而发布失败：玩家侧会短暂没有可下载的补丁，必须复原 dist
        _rollback_publish(batch_dir.name, archived)
        raise
    logger.info("已发布: %s -> %s", batch_dir.name, mpq_target.relative_to(settings.project_root))
    if skipped:
        logger.info("已跳过（已发布）: %s", ", ".join(skipped))
    logger.info("共发布 1 个批次。发布即上架，玩家可在「补丁下载」页获取。")
    return {
        "published": [{"batch": batch_dir.name, "path": str(mpq_target)}],
        "skipped": skipped,
        "archived": archived,
        "preview": preview,
        "next_number": start_number,
    }
