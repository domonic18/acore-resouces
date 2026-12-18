"""find_jobs 的任务范围判定单元测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.patches.mount_builder import MountPatchBuilderError, find_jobs
from tests.factories import write_job

# 真实存在的坐骑资源 ID（build_job_context 要按 ID 回读 YAML 真相源）
RESOURCE_IDS = (3, 4, 11, 46)


def _write_job(jobs_dir: Path, resource_id: int, status: str) -> str:
    """落一个任务记录并返回 job id。"""
    job_id = f"mount_{resource_id:04d}"
    write_job(
        jobs_dir, job_id, resource_name="测试坐骑", resource_model_folder="TestMount", status=status
    )
    return job_id


@pytest.fixture
def jobs_dir(tmp_path: Path) -> Path:
    path = tmp_path / "patch-jobs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_explicit_job_ids_ignore_status(jobs_dir: Path) -> None:
    """显式指定任务时不过滤状态——已发布的任务也允许重建。

    用户点名要构建哪个任务就是覆盖意图；若这里仍按状态过滤，
    「重新生成已发布坐骑的补丁」会直接报「没有可处理的任务」。
    """
    applied = _write_job(jobs_dir, RESOURCE_IDS[0], "applied")
    requested = _write_job(jobs_dir, RESOURCE_IDS[1], "requested")

    contexts, _ = find_jobs(jobs_dir, False, [applied, requested])
    assert {ctx.job_id for ctx in contexts} == {applied, requested}


def test_all_requested_excludes_applied(jobs_dir: Path) -> None:
    """构建全部时排除已发布任务，避免每次都把已发布批次重做一遍。"""
    _write_job(jobs_dir, RESOURCE_IDS[0], "applied")
    requested = _write_job(jobs_dir, RESOURCE_IDS[1], "requested")
    generated = _write_job(jobs_dir, RESOURCE_IDS[2], "generated")
    failed = _write_job(jobs_dir, RESOURCE_IDS[3], "failed")

    contexts, rebuild = find_jobs(jobs_dir, True, None)
    assert {ctx.job_id for ctx in contexts} == {requested, generated, failed}
    assert rebuild == {generated}


def test_requires_jobs_or_all_requested(jobs_dir: Path) -> None:
    """既没点名任务也没要求全部时直接报错，不做「静默无事可做」。"""
    with pytest.raises(MountPatchBuilderError, match="请指定 --jobs 或 --all-requested"):
        find_jobs(jobs_dir, False, None)


def test_all_requested_requires_existing_jobs_dir(jobs_dir: Path) -> None:
    """--all-requested 而任务目录不存在时明确报错。"""
    with pytest.raises(MountPatchBuilderError, match="补丁任务目录不存在"):
        find_jobs(jobs_dir / "missing", True, None)


def test_all_requested_without_buildable_jobs_raises(jobs_dir: Path) -> None:
    """全部任务都已发布时「构建全部」没有可处理的任务。"""
    _write_job(jobs_dir, RESOURCE_IDS[0], "applied")

    with pytest.raises(MountPatchBuilderError, match="没有可处理的任务"):
        find_jobs(jobs_dir, True, None)


def test_corrupt_job_json_skipped_with_warning(
    jobs_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """损坏的 job.json 跳过并告警，不影响其余任务。"""
    good = _write_job(jobs_dir, RESOURCE_IDS[0], "requested")
    broken = jobs_dir / "mount_9999"
    broken.mkdir()
    (broken / "job.json").write_text("{bad json", encoding="utf-8")

    contexts, _ = find_jobs(jobs_dir, True, None)

    assert [ctx.job_id for ctx in contexts] == [good]
    assert "跳过任务 mount_9999" in capsys.readouterr().out


def test_dir_without_job_json_skipped_silently(
    jobs_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """目录里没有 job.json（非损坏）时静默跳过，不误报「损坏」。"""
    (jobs_dir / "mount_0003").mkdir()
    good = _write_job(jobs_dir, RESOURCE_IDS[1], "requested")

    contexts, _ = find_jobs(jobs_dir, True, None)

    assert [ctx.job_id for ctx in contexts] == [good]
    assert "损坏" not in capsys.readouterr().out


def test_job_with_missing_resource_skipped(
    jobs_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """资源 YAML 已删除的任务跳过并告警，其余任务照常构建。"""
    good = _write_job(jobs_dir, RESOURCE_IDS[0], "requested")
    _write_job(jobs_dir, 9999, "requested")

    contexts, _ = find_jobs(jobs_dir, True, None)

    assert [ctx.job_id for ctx in contexts] == [good]
    out = capsys.readouterr().out
    assert "跳过任务 mount_9999" in out
    assert "已不存在" in out
