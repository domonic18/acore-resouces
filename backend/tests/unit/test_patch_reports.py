"""校验报告读取服务的回退逻辑单元测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.audit import reports
from app.patches import store
from tests.factories import write_job


@pytest.fixture
def fake_reports(workspace_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> Path:
    """在临时 reports 目录放一个含单个任务的批次报告（目录由 workspace_dirs 指向）。"""
    reports_dir = workspace_dirs["reports"]
    batch_dir = reports_dir / "20260101_000000"
    batch_dir.mkdir(parents=True)
    (batch_dir / "validation-report.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-01-01T00:00:00+00:00",
                "batch_size": 1,
                "job_ids": ["mount_0003"],
                "all_passed": True,
                "jobs": [
                    {
                        "job_id": "mount_0003",
                        "mount_name": "测试坐骑",
                        "passed": True,
                        "checks": [
                            {
                                "name": "spell_id_matches_item_template_spellid_2",
                                "passed": True,
                                "severity": "error",
                                "expected": 1,
                                "actual": 1,
                                "message": "一致",
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(store._batch_index, "index", None)
    monkeypatch.setattr(store._batch_index, "stamp", None)
    return reports_dir


def test_find_batch_for_job(fake_reports: Path) -> None:
    assert store.find_batch_for_job("mount_0003") == "20260101_000000"
    assert store.find_batch_for_job("mount_9999") is None


def test_report_falls_back_to_batch_when_registration_lost(
    fake_reports: Path, workspace_dirs: dict[str, Path]
) -> None:
    """任务自身登记丢失时，从批次报告反查该任务的记录。"""
    write_job(workspace_dirs["patch_jobs"], "mount_0003", output={})

    report = reports.load_validation_report_by_job("mount_0003")
    assert report.batch == "20260101_000000"
    assert len(report.jobs) == 1
    assert report.jobs[0].job_id == "mount_0003"
    assert report.jobs[0].mount_name == "测试坐骑"


def test_report_raises_when_no_report_anywhere(
    fake_reports: Path, workspace_dirs: dict[str, Path]
) -> None:
    write_job(workspace_dirs["patch_jobs"], "mount_8888", output={})

    with pytest.raises(FileNotFoundError):
        reports.load_validation_report_by_job("mount_8888")
