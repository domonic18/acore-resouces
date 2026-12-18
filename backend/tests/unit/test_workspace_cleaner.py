"""工作区中间产物清理服务单元测试。"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from app.core.config import settings
from app.schemas.resource import AddedStatus, DebugStatus, Mount
from app.services import patch_lineup, workspace_cleaner
from app.services.workspace_cleaner import (
    WorkspaceCleanerError,
    clean_workspace,
    prune_build_batches,
)

PROTECT_REASON = workspace_cleaner.PROTECTED_REASON


def _lineup(*mount_ids: int) -> patch_lineup.LineupSnapshot:
    """指定 id 的坐骑组成阵容快照（其余均为空）。"""
    mounts = tuple(
        Mount(
            id=mount_id,
            model_folder=f"m{mount_id}",
            debug_status=DebugStatus.PASSED,
            added_status=AddedStatus.TESTING,
            official_db={"name": f"坐骑{mount_id}"},
            db={"item_template": {"entry": 90001}},
        )
        for mount_id in mount_ids
    )
    return patch_lineup.LineupSnapshot(resources=mounts, excluded=())


@pytest.fixture
def cleaner_dirs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Path]:
    """把清理范围五目录指向临时目录，展示路径相对 tmp_path；阵容默认为空。"""
    dirs = {
        "patch_jobs": tmp_path / "patch-jobs",
        "mpq": tmp_path / "mpq",
        "reports": tmp_path / "reports",
        "dist": tmp_path / "dist",
        "superseded": tmp_path / "dist-superseded",
    }
    for d in dirs.values():
        d.mkdir(parents=True)
    monkeypatch.setattr(workspace_cleaner, "PATCH_JOBS_DIR", dirs["patch_jobs"])
    monkeypatch.setattr(workspace_cleaner, "MPQ_DIR", dirs["mpq"])
    monkeypatch.setattr(workspace_cleaner, "REPORTS_DIR", dirs["reports"])
    monkeypatch.setattr(workspace_cleaner, "DIST_DIR", dirs["dist"])
    monkeypatch.setattr(workspace_cleaner, "DIST_SUPERSEDED_DIR", dirs["superseded"])
    monkeypatch.setattr(settings, "project_root", tmp_path)
    monkeypatch.setattr(patch_lineup, "derive_lineup", lambda: _lineup())
    return dirs


def _batch(parent: Path, name: str, size: int = 100, *, jobs: list[str] | None = None) -> Path:
    batch = parent / name
    batch.mkdir()
    (batch / "patch-mounts.mpq").write_bytes(b"x" * size)
    if jobs is not None:
        (batch / "manifest.json").write_text(
            json.dumps({"batch": name, "mode": "staging", "jobs": jobs}), encoding="utf-8"
        )
    return batch


def _production_batch(parent: Path, name: str) -> Path:
    """--release 构建的批次：manifest 带 mode=production。"""
    batch = _batch(parent, name)
    (batch / "manifest.json").write_text(
        json.dumps({"batch": name, "mode": "production"}), encoding="utf-8"
    )
    return batch


def _job(jobs_dir: Path, job_id: str, status: str | None) -> Path:
    """建任务目录；status=None 写坏 JSON，模拟状态不可读。"""
    job = jobs_dir / job_id
    job.mkdir()
    body = "{" if status is None else json.dumps({"status": status})
    (job / "job.json").write_text(body, encoding="utf-8")
    return job


def _make_tree(cleaner_dirs: dict[str, Path]) -> None:
    """构造含已发布/未发布/归档批次与任务记录的假工作区。

    批次按时间戳命名：090000（旧未发布）/ 120000（最新未发布，默认受保护）/
    130000（已发布）；dist-superseded 三份，留存 2 份后最旧的 080000 被清理。
    """
    _job(cleaner_dirs["patch_jobs"], "mount_0003", "generated")
    _job(cleaner_dirs["patch_jobs"], "mount_0004", "applied")
    (cleaner_dirs["patch_jobs"] / "not-a-job").mkdir()

    for name in ("20260101_090000", "20260101_120000"):
        _batch(cleaner_dirs["mpq"], name)
        report = cleaner_dirs["reports"] / name
        report.mkdir()
        (report / "validation-report.json").write_text("{}", encoding="utf-8")
    _batch(cleaner_dirs["mpq"], "20260102_130000", size=50)
    dist_batch = cleaner_dirs["dist"] / "20260102_130000"
    dist_batch.mkdir()
    (dist_batch / "patch-zhCN-6.mpq").write_bytes(b"z")
    (cleaner_dirs["mpq"] / "notes.txt").write_text("x", encoding="utf-8")
    (cleaner_dirs["reports"] / "duplicate-id-report").mkdir()

    for name in ("20260101_080000", "20260101_080500", "20260101_081000"):
        archived = _batch(cleaner_dirs["superseded"], name, size=10)
        (archived / "patch-zhCN-6.mpq").write_bytes(b"old")


def _reasons(result: dict, *, skipped: bool = False) -> dict[str, str]:
    items = result["skipped"] if skipped else result["targets"]
    return {item["path"]: item["reason"] for item in items}


def test_dry_run_lists_without_deleting(cleaner_dirs: dict[str, Path]) -> None:
    """默认 dry-run：旧未发布批次与超留存的归档是目标；最新批次、任务记录不碰。"""
    _make_tree(cleaner_dirs)
    result = clean_workspace()

    assert result["dry_run"] is True
    reasons = _reasons(result)
    assert "mpq/20260101_090000" in reasons
    assert "reports/20260101_090000" in reasons
    assert "dist-superseded/20260101_080000" in reasons
    assert result["total_size_bytes"] > 0
    # 任务记录默认不在范围内；最新未发布批次受保护
    assert not any("patch-jobs" in p for p in reasons)
    assert not any("20260101_120000" in p for p in reasons)
    assert not any("20260101_080500" in p or "20260101_081000" in p for p in reasons)

    skipped = _reasons(result, skipped=True)
    assert skipped["mpq/20260101_120000"] == PROTECT_REASON
    assert skipped["reports/20260101_120000"] == PROTECT_REASON
    assert skipped["dist-superseded/20260101_080500"] == "回滚保留"
    assert skipped["dist-superseded/20260101_081000"] == "回滚保留"
    assert skipped["mpq/20260102_130000"] == "已发布批次"
    assert skipped["reports/duplicate-id-report"] == "非批次目录"

    # 未删除任何内容
    assert (cleaner_dirs["mpq"] / "20260101_090000").exists()
    assert (cleaner_dirs["superseded"] / "20260101_080000").exists()
    assert (cleaner_dirs["patch_jobs"] / "mount_0003").exists()


def test_execute_removes_targets_keeps_protected(cleaner_dirs: dict[str, Path]) -> None:
    """执行清理删除目标，保留最新批次、已发布批次、回滚点与异常目录。"""
    _make_tree(cleaner_dirs)
    result = clean_workspace(execute=True)

    assert result["dry_run"] is False
    assert result["errors"] == []
    assert not (cleaner_dirs["mpq"] / "20260101_090000").exists()
    assert not (cleaner_dirs["reports"] / "20260101_090000").exists()
    assert not (cleaner_dirs["superseded"] / "20260101_080000").exists()

    assert (cleaner_dirs["mpq"] / "20260101_120000").exists()
    assert (cleaner_dirs["reports"] / "20260101_120000").exists()
    assert (cleaner_dirs["mpq"] / "20260102_130000").exists()
    assert (cleaner_dirs["superseded"] / "20260101_080500").exists()
    assert (cleaner_dirs["superseded"] / "20260101_081000").exists()
    assert (cleaner_dirs["reports"] / "duplicate-id-report").exists()
    assert (cleaner_dirs["patch_jobs"] / "mount_0003").exists()

    # dist 永不在目标内
    assert all("dist" not in Path(t["path"]).parts for t in result["targets"])


def test_include_jobs_keeps_open_and_lineup_jobs(
    cleaner_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """include_jobs=True 才删任务记录；requested、阵容与所在调试批次仍保留的任务不删。

    `generated` 是每次构建后的终态：只有在受保护批次的 manifest 里才算在调，
    只出现在将被清理的批次里的 generated 任务跟随批次一起走。
    """
    _make_tree(cleaner_dirs)
    for name, jobs in (("20260101_090000", ["mount_0007"]), ("20260101_120000", ["mount_0008"])):
        (cleaner_dirs["mpq"] / name / "manifest.json").write_text(
            json.dumps({"batch": name, "mode": "staging", "jobs": jobs}), encoding="utf-8"
        )
    _job(cleaner_dirs["patch_jobs"], "mount_0005", "failed")
    _job(cleaner_dirs["patch_jobs"], "mount_0006", "requested")
    _job(cleaner_dirs["patch_jobs"], "mount_0007", "generated")
    _job(cleaner_dirs["patch_jobs"], "mount_0008", "generated")
    _job(cleaner_dirs["patch_jobs"], "mount_0009", "generated")
    monkeypatch.setattr(patch_lineup, "derive_lineup", lambda: _lineup(4, 9))

    result = clean_workspace(execute=True, include_jobs=True)

    assert not (cleaner_dirs["patch_jobs"] / "mount_0003").exists()  # generated 但无批次引用
    assert (cleaner_dirs["patch_jobs"] / "mount_0004").exists()  # applied + 阵容
    assert (cleaner_dirs["patch_jobs"] / "mount_0006").exists()  # requested：进行中
    assert not (cleaner_dirs["patch_jobs"] / "mount_0005").exists()  # failed 且不在阵容
    assert not (cleaner_dirs["patch_jobs"] / "mount_0007").exists()  # 所在批次被清理
    assert (cleaner_dirs["patch_jobs"] / "mount_0008").exists()  # 所在批次受保护
    assert (cleaner_dirs["patch_jobs"] / "mount_0009").exists()  # generated + 阵容
    assert (cleaner_dirs["patch_jobs"] / "not-a-job").exists()
    reasons = _reasons(result)
    assert reasons["patch-jobs/mount_0005"] == "任务记录"
    assert reasons["patch-jobs/mount_0007"] == "任务记录"
    skipped = _reasons(result, skipped=True)
    assert skipped["patch-jobs/mount_0006"] == workspace_cleaner.OPEN_JOB_REASON
    assert skipped["patch-jobs/mount_0008"] == workspace_cleaner.DEBUGGING_JOB_REASON
    assert skipped["patch-jobs/mount_0004"] == workspace_cleaner.LINEUP_JOB_REASON
    assert skipped["patch-jobs/mount_0009"] == workspace_cleaner.LINEUP_JOB_REASON
    assert skipped["patch-jobs/not-a-job"] == "非任务目录"


def test_generated_job_kept_only_while_its_batch_survives(
    cleaner_dirs: dict[str, Path],
) -> None:
    """keep_latest=0 时没有任何调试批次受保护，其 generated 任务随之清理。"""
    _batch(cleaner_dirs["mpq"], "20260101_120000", jobs=["mount_0003"])
    _job(cleaner_dirs["patch_jobs"], "mount_0003", "generated")

    result = clean_workspace(include_jobs=True, keep_latest=0)

    assert "mpq/20260101_120000" in _reasons(result)
    assert "patch-jobs/mount_0003" in _reasons(result)


def test_include_jobs_cleans_applied_job_outside_lineup(cleaner_dirs: dict[str, Path]) -> None:
    """applied 只代表导入过测试服：不在阵容的 applied 任务可清理。"""
    _make_tree(cleaner_dirs)

    result = clean_workspace(execute=True, include_jobs=True)

    assert not (cleaner_dirs["patch_jobs"] / "mount_0004").exists()
    assert _reasons(result)["patch-jobs/mount_0004"] == "任务记录"


def test_unreadable_job_status_is_skipped(cleaner_dirs: dict[str, Path]) -> None:
    """job.json 缺失/损坏时状态不可读——跳过不删，宁可留着也不误删。"""
    _job(cleaner_dirs["patch_jobs"], "mount_0005", None)
    (cleaner_dirs["patch_jobs"] / "mount_0006").mkdir()

    result = clean_workspace(execute=True, include_jobs=True)

    assert (cleaner_dirs["patch_jobs"] / "mount_0005").exists()
    assert (cleaner_dirs["patch_jobs"] / "mount_0006").exists()
    assert _reasons(result, skipped=True)["patch-jobs/mount_0005"] == "任务状态不可读"
    assert _reasons(result, skipped=True)["patch-jobs/mount_0006"] == "任务状态不可读"


def test_keep_latest_zero_removes_all_unpublished(cleaner_dirs: dict[str, Path]) -> None:
    """keep_latest=0 关掉保护：全部未发布批次都清理。"""
    _make_tree(cleaner_dirs)

    clean_workspace(execute=True, keep_latest=0)

    assert not (cleaner_dirs["mpq"] / "20260101_090000").exists()
    assert not (cleaner_dirs["mpq"] / "20260101_120000").exists()
    assert (cleaner_dirs["mpq"] / "20260102_130000").exists()


def test_keep_latest_two_protects_two_newest(cleaner_dirs: dict[str, Path]) -> None:
    """keep_latest=2：最新两个未发布批次都保护，只清更旧的。"""
    _batch(cleaner_dirs["mpq"], "20260101_080000")
    _make_tree(cleaner_dirs)

    clean_workspace(execute=True, keep_latest=2)

    assert not (cleaner_dirs["mpq"] / "20260101_080000").exists()
    assert (cleaner_dirs["mpq"] / "20260101_090000").exists()
    assert (cleaner_dirs["mpq"] / "20260101_120000").exists()


def test_include_published_cleans_published_batch(cleaner_dirs: dict[str, Path]) -> None:
    """include_published=True 时已发布调试批次的构建侧残留纳入清理。"""
    _make_tree(cleaner_dirs)
    clean_workspace(execute=True, include_published=True)

    assert not (cleaner_dirs["mpq"] / "20260102_130000").exists()
    # dist 中的发布产物仍然保留；最新未发布批次仍受保护
    assert (cleaner_dirs["dist"] / "20260102_130000" / "patch-zhCN-6.mpq").exists()
    assert (cleaner_dirs["mpq"] / "20260101_120000").exists()


def test_production_batch_is_never_cleaned(cleaner_dirs: dict[str, Path]) -> None:
    """发布批次（mode=production）是 publish 的唯一来源：include_published 也不删。"""
    _make_tree(cleaner_dirs)
    _production_batch(cleaner_dirs["mpq"], "20260103_140000")
    (cleaner_dirs["reports"] / "20260103_140000").mkdir()
    # 已发布到 dist 的发布批次同样受保护
    published = _production_batch(cleaner_dirs["mpq"], "20260104_150000")
    (cleaner_dirs["reports"] / "20260104_150000").mkdir()
    dist_batch = cleaner_dirs["dist"] / "20260104_150000"
    dist_batch.mkdir()
    (dist_batch / "patch-zhCN-6.mpq").write_bytes(b"z")

    result = clean_workspace(execute=True, include_published=True, keep_latest=0)

    assert (cleaner_dirs["mpq"] / "20260103_140000").exists()
    assert (cleaner_dirs["reports"] / "20260103_140000").exists()
    assert published.exists()
    assert (cleaner_dirs["reports"] / "20260104_150000").exists()
    # 调试批次不受影响：keep_latest=0 + include_published 全清
    assert not (cleaner_dirs["mpq"] / "20260101_120000").exists()
    assert not (cleaner_dirs["mpq"] / "20260102_130000").exists()
    skipped = _reasons(result, skipped=True)
    for path in (
        "mpq/20260103_140000",
        "reports/20260103_140000",
        "mpq/20260104_150000",
        "reports/20260104_150000",
    ):
        assert skipped[path] == workspace_cleaner.PRODUCTION_REASON


def test_production_batch_detected_via_dist_manifest(cleaner_dirs: dict[str, Path]) -> None:
    """mpq/ 侧批次目录没有 manifest 时沿 dist/ 回查，三处判定一致。"""
    dist_batch = cleaner_dirs["dist"] / "20260103_140000"
    dist_batch.mkdir()
    (dist_batch / "patch-zhCN-6.mpq").write_bytes(b"z")
    (dist_batch / "manifest.json").write_text(
        json.dumps({"batch": "20260103_140000", "mode": "production"}), encoding="utf-8"
    )
    _batch(cleaner_dirs["mpq"], "20260103_140000")

    result = clean_workspace(execute=True, include_published=True, keep_latest=0)

    assert (cleaner_dirs["mpq"] / "20260103_140000").exists()
    assert (
        _reasons(result, skipped=True)["mpq/20260103_140000"] == workspace_cleaner.PRODUCTION_REASON
    )


def test_keep_latest_counts_only_staging_batches(cleaner_dirs: dict[str, Path]) -> None:
    """keep_latest 只数调试批次：发布批次不占名额，也不依赖名额。"""
    _batch(cleaner_dirs["mpq"], "20260101_090000")
    _production_batch(cleaner_dirs["mpq"], "20260103_140000")

    clean_workspace(execute=True, keep_latest=1)

    assert (cleaner_dirs["mpq"] / "20260101_090000").exists()
    assert (cleaner_dirs["mpq"] / "20260103_140000").exists()

    clean_workspace(execute=True, keep_latest=0)

    assert not (cleaner_dirs["mpq"] / "20260101_090000").exists()
    assert (cleaner_dirs["mpq"] / "20260103_140000").exists()


def test_archived_batch_reports_follow_retention(cleaner_dirs: dict[str, Path]) -> None:
    """已归档批次的报告跟随归档留存：留存内的跳过，超出留存的清理。"""
    _make_tree(cleaner_dirs)
    for name in ("20260101_080000", "20260101_080500"):
        report = cleaner_dirs["reports"] / name
        report.mkdir()
        (report / "validation-report.json").write_text("{}", encoding="utf-8")

    result = clean_workspace(execute=True)

    assert not (cleaner_dirs["reports"] / "20260101_080000").exists()
    assert (cleaner_dirs["reports"] / "20260101_080500").exists()
    assert _reasons(result)["reports/20260101_080000"] == "已归档批次的报告"
    assert _reasons(result, skipped=True)["reports/20260101_080500"] == "回滚保留批次的报告"


def test_older_than_filters_recent_dirs(cleaner_dirs: dict[str, Path]) -> None:
    """older_than_days 过滤近期目录，仅清理更早的（含归档）。"""
    _make_tree(cleaner_dirs)
    old_time = time.time() - 10 * 86400
    for path in (
        cleaner_dirs["mpq"] / "20260101_090000",
        cleaner_dirs["superseded"] / "20260101_080000",
    ):
        os.utime(path, (old_time, old_time))

    result = clean_workspace(older_than_days=7, include_jobs=True, keep_latest=0)
    paths = [t["path"] for t in result["targets"]]
    assert "mpq/20260101_090000" in paths  # 10 天前 → 清理
    assert "dist-superseded/20260101_080000" in paths
    assert not any("mount_0003" in p for p in paths)  # 刚创建 → 未到期
    assert not any("20260101_120000" in p for p in paths)

    skipped = [s["reason"] for s in result["skipped"]]
    # 非阵容 generated/applied 任务 / 旧批次的报告（未改 mtime）/ 120000 批次的
    # mpq 与报告，共 5 项
    assert skipped.count("未到期") == 5


def test_clean_refused_while_building(
    cleaner_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """构建运行中拒绝清理。"""
    monkeypatch.setattr(
        "app.services.workspace_cleaner.get_build_status", lambda: {"running": True}
    )
    with pytest.raises(WorkspaceCleanerError):
        clean_workspace()


def test_clean_empty_workspace(cleaner_dirs: dict[str, Path]) -> None:
    """空工作区返回空结果而非报错。"""
    result = clean_workspace()
    assert result["targets"] == []
    assert result["total_size_bytes"] == 0


def test_prune_build_batches_keeps_current_and_latest(
    cleaner_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """构建收尾自动修剪：不查构建状态，只留最新 N 个未发布批次。"""
    _make_tree(cleaner_dirs)
    current = _batch(cleaner_dirs["mpq"], "20260103_150000")
    (cleaner_dirs["reports"] / "20260103_150000").mkdir()
    monkeypatch.setattr(
        "app.services.workspace_cleaner.get_build_status",
        lambda: pytest.fail("构建收尾时状态仍是 running，不能查构建状态"),
    )

    pruned = prune_build_batches(2, current.name)

    assert sorted(pruned) == [
        "mpq/20260101_090000",
        "reports/20260101_090000",
    ]
    assert current.exists()
    assert (cleaner_dirs["mpq"] / "20260101_120000").exists()
    # 已发布批次、任务记录、归档都不在自动修剪范围内
    assert (cleaner_dirs["mpq"] / "20260102_130000").exists()
    assert (cleaner_dirs["patch_jobs"] / "mount_0003").exists()
    assert (cleaner_dirs["superseded"] / "20260101_080000").exists()


def test_prune_build_batches_keeps_production(
    cleaner_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """构建收尾自动修剪不碰发布批次：只修剪更旧的调试批次。"""
    _make_tree(cleaner_dirs)
    _production_batch(cleaner_dirs["mpq"], "20260103_140000")
    (cleaner_dirs["reports"] / "20260103_140000").mkdir()
    current = _batch(cleaner_dirs["mpq"], "20260104_150000")
    monkeypatch.setattr(
        "app.services.workspace_cleaner.get_build_status", lambda: {"running": True}
    )

    pruned = prune_build_batches(2, current.name)

    assert sorted(pruned) == [
        "mpq/20260101_090000",
        "reports/20260101_090000",
    ]
    assert (cleaner_dirs["mpq"] / "20260103_140000").exists()
    assert (cleaner_dirs["reports"] / "20260103_140000").exists()
    # 调试名额不被发布批次占用：keep_latest=2 = 当前批次 + 最新一份调试批次
    assert (cleaner_dirs["mpq"] / "20260101_120000").exists()


def test_prune_build_batches_disabled_when_keep_zero(
    cleaner_dirs: dict[str, Path],
) -> None:
    """keep_latest<=0 关闭自动修剪。"""
    _make_tree(cleaner_dirs)

    assert prune_build_batches(0, "20260101_120000") == []
    assert (cleaner_dirs["mpq"] / "20260101_090000").exists()


def test_prune_build_batches_reports_failures(
    cleaner_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """删除失败只回报，不抛出——不能拖垮已完成的构建。"""
    _make_tree(cleaner_dirs)
    monkeypatch.setattr(
        "app.services.workspace_cleaner._remove_targets",
        lambda targets: [{"path": t["path"], "error": "busy"} for t in targets],
    )
    logs: list[str] = []

    pruned = prune_build_batches(1, "20260101_120000", log=logs.append)

    assert pruned == []
    assert any("自动修剪失败" in line for line in logs)


def test_prune_keeps_archived_batch_reports(cleaner_dirs: dict[str, Path]) -> None:
    """构建收尾修剪不碰归档批次的报告——回滚点要留着校验依据。

    回归用例：归档批次已移出 dist，`is_batch_published` 判 False，曾被当
    「未发布批次」连报告一起删掉，而 `patch clean` 明确按留存保留它。
    """
    _make_tree(cleaner_dirs)
    archived_report = cleaner_dirs["reports"] / "20260101_080500"
    archived_report.mkdir()
    (archived_report / "validation-report.json").write_text("{}", encoding="utf-8")
    current = _batch(cleaner_dirs["mpq"], "20260103_150000")

    pruned = prune_build_batches(2, current.name)

    assert archived_report.exists()
    assert not any("20260101_080500" in path for path in pruned)


def test_archived_reports_respect_older_than(cleaner_dirs: dict[str, Path]) -> None:
    """归档批次的报告同样受 older_than 约束：归档本体未到期时报告也不许删。"""
    _make_tree(cleaner_dirs)
    report = cleaner_dirs["reports"] / "20260101_080000"
    report.mkdir()
    (report / "validation-report.json").write_text("{}", encoding="utf-8")

    result = clean_workspace(older_than_days=7, keep_latest=0)

    assert _reasons(result, skipped=True)["reports/20260101_080000"] == "未到期"
    assert "reports/20260101_080000" not in _reasons(result)
