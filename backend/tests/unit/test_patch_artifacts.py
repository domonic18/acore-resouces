"""补丁产物清单服务（app.patches.artifacts）单元测试。

产物路径以项目相对字符串登记在 job.json，这里验证：按资源过滤批次级 SQL 列表、
从 MPQ 路径推断批次并附上发布副本与说明文件、登记丢失时回退到批次聚合清单。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.patches import artifacts
from app.schemas.patch import JobArtifactsOut
from tests.factories import FAKE_MPQ_BYTES, make_batch_dir, write_job

BATCH = "20261121_013605"
JOB_ID = "mount_0003"


def _touch(root: Path, relative: str, content: str = "x") -> str:
    """在项目根下落一个文件，返回项目相对路径（与 job.json 登记口径一致）。"""
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return relative


def _by_kind(result: JobArtifactsOut, kind: str) -> list:
    return [entry for entry in result.entries if entry.kind == kind]


def test_invalid_job_id_rejected(workspace_dirs: dict[str, Path]) -> None:
    """路径穿越形态的任务 ID 与不存在的任务都按不存在处理。"""
    with pytest.raises(FileNotFoundError):
        artifacts.load_job_artifacts("../secret")
    with pytest.raises(FileNotFoundError):
        artifacts.load_job_artifacts("mount_9999")


def test_sql_entries_filtered_by_resource_id(workspace_dirs: dict[str, Path]) -> None:
    """sql_files 是批次级列表，只保留本任务（目录名含资源 ID 前缀）的文件。"""
    own = _touch(
        workspace_dirs["root"],
        "workspace/patch-jobs/mount_0003/sql/mounts/0003_TestMount/data.sql",
        "-- 0003",
    )
    other = _touch(
        workspace_dirs["root"],
        "workspace/patch-jobs/mount_0003/sql/mounts/0004_Other/data.sql",
    )
    write_job(
        workspace_dirs["patch_jobs"], JOB_ID, status="generated", output={"sql_files": [own, other]}
    )

    result = artifacts.load_job_artifacts(JOB_ID)

    (entry,) = _by_kind(result, "sql")
    assert entry.path == own
    assert entry.exists and not entry.is_dir
    assert entry.size_bytes == len("-- 0003")
    assert entry.url == f"/api/preview/file/{own}"
    assert result.batch is None


def test_missing_sql_file_has_no_download_url(workspace_dirs: dict[str, Path]) -> None:
    """登记了但磁盘上已不存在的产物：exists=False、无 URL、无大小。"""
    gone = "workspace/patch-jobs/mount_0003/sql/mounts/0003_Gone/data.sql"
    write_job(workspace_dirs["patch_jobs"], JOB_ID, output={"sql_files": [gone]})

    (entry,) = _by_kind(artifacts.load_job_artifacts(JOB_ID), "sql")

    assert entry.path == gone
    assert not entry.exists
    assert entry.url is None
    assert entry.size_bytes is None


def test_mpq_entry_with_published_copy_and_batch_meta(workspace_dirs: dict[str, Path]) -> None:
    """MPQ 条目附带 dist 发布副本与批次说明文件；批次名从 MPQ 路径推断。"""
    root = workspace_dirs["root"]
    make_batch_dir(
        root / "mpq",
        BATCH,
        manifest={"jobs": [JOB_ID], "mode": "staging"},
        files={"changelog.md": "# 变更"},
    )
    make_batch_dir(root / "dist", BATCH, archive="patch-zhCN-6.mpq")
    mpq = f"mpq/{BATCH}/patch-mounts.mpq"
    write_job(workspace_dirs["patch_jobs"], JOB_ID, status="applied", output={"mpq": mpq})

    result = artifacts.load_job_artifacts(JOB_ID)

    assert result.batch == BATCH
    (built,) = _by_kind(result, "mpq")
    assert built.path == mpq
    assert built.exists and built.size_bytes == len(FAKE_MPQ_BYTES)
    (published,) = _by_kind(result, "mpq_published")
    assert published.path == f"dist/{BATCH}/patch-zhCN-6.mpq"
    assert published.exists
    assert published.url == f"/api/preview/file/dist/{BATCH}/patch-zhCN-6.mpq"
    meta = {entry.path: entry for entry in _by_kind(result, "batch_meta")}
    assert set(meta) == {
        f"mpq/{BATCH}/{name}" for name in ("manifest.json", "changelog.md", "readme.txt")
    }
    assert meta[f"mpq/{BATCH}/manifest.json"].url, "随包分发的清单存在时应可下载"
    assert meta[f"mpq/{BATCH}/readme.txt"].url is None, "未随包分发的说明文件不应有下载链接"
    assert all(not entry.is_dir for entry in meta.values())


def test_unpublished_batch_has_no_published_entry(workspace_dirs: dict[str, Path]) -> None:
    """dist 下无该批次、或批次目录里还没有正式补丁包时，只有构建侧 MPQ 条目。"""
    root = workspace_dirs["root"]
    make_batch_dir(root / "mpq", BATCH)
    (root / "dist" / BATCH).mkdir(parents=True)  # 发布目录已建但包未落
    write_job(workspace_dirs["patch_jobs"], JOB_ID, output={"mpq": f"mpq/{BATCH}/patch-mounts.mpq"})

    result = artifacts.load_job_artifacts(JOB_ID)

    assert result.batch == BATCH
    assert _by_kind(result, "mpq_published") == []


def test_fallback_batch_missing_from_batch_list_returns_empty(
    workspace_dirs: dict[str, Path],
) -> None:
    """批次报告还在、但已无任何任务登记该批次的 MPQ 时回退查不到，清单为空。"""
    reports = workspace_dirs["reports"] / BATCH
    reports.mkdir(parents=True)
    (reports / "validation-report.json").write_text(
        json.dumps({"jobs": [{"job_id": JOB_ID}]}), encoding="utf-8"
    )
    write_job(workspace_dirs["patch_jobs"], JOB_ID)

    result = artifacts.load_job_artifacts(JOB_ID)

    assert result.batch is None
    assert result.entries == []


def test_report_entries_and_dbc_dir(workspace_dirs: dict[str, Path]) -> None:
    """校验/审计报告是可下载的文件条目；DBC 源目录是 is_dir 条目且不可下载。"""
    root = workspace_dirs["root"]
    report = _touch(root, f"workspace/reports/{BATCH}/validation-report.json", "{}")
    audit = _touch(root, f"workspace/reports/{BATCH}/audit-report.json", "{}")
    (root / "data/wow-dbc/src/dbc").mkdir(parents=True)
    write_job(
        workspace_dirs["patch_jobs"],
        JOB_ID,
        output={
            "validation_report": report,
            "audit": audit,
            "dbc_dir": "data/wow-dbc/src/dbc",
        },
    )

    result = artifacts.load_job_artifacts(JOB_ID)

    assert [entry.path for entry in _by_kind(result, "validation_report")] == [report]
    assert [entry.path for entry in _by_kind(result, "audit")] == [audit]
    (dbc_dir,) = _by_kind(result, "dbc_dir")
    assert dbc_dir.path == "data/wow-dbc/src/dbc"
    assert dbc_dir.exists and dbc_dir.is_dir
    assert dbc_dir.url is None and dbc_dir.size_bytes is None
    assert result.batch is None, "没有 MPQ 登记时推不出批次"


def test_missing_dbc_dir_marked_absent(workspace_dirs: dict[str, Path]) -> None:
    """DBC 源目录被清理后条目仍在清单里，但 exists=False。"""
    write_job(workspace_dirs["patch_jobs"], JOB_ID, output={"dbc_dir": "data/wow-dbc/src/gone"})

    (dbc_dir,) = _by_kind(artifacts.load_job_artifacts(JOB_ID), "dbc_dir")

    assert not dbc_dir.exists and dbc_dir.is_dir


def test_empty_artifacts_fall_back_to_batch_output(workspace_dirs: dict[str, Path]) -> None:
    """任务被重建后产物登记丢失：回退到所属批次的聚合清单，再按本任务过滤。"""
    root = workspace_dirs["root"]
    reports = workspace_dirs["reports"] / BATCH
    reports.mkdir(parents=True)
    (reports / "validation-report.json").write_text(
        json.dumps({"jobs": [{"job_id": JOB_ID}, {"job_id": "mount_0004"}]}),
        encoding="utf-8",
    )
    make_batch_dir(root / "mpq", BATCH)
    own_sql = _touch(root, "workspace/patch-jobs/mount_0004/sql/mounts/0003_TestMount/data.sql")
    other_sql = _touch(root, "workspace/patch-jobs/mount_0004/sql/mounts/0004_Other/data.sql")
    report_rel = f"workspace/reports/{BATCH}/validation-report.json"
    write_job(  # 同批次的另一个任务仍持有完整登记
        workspace_dirs["patch_jobs"],
        "mount_0004",
        status="generated",
        output={
            "mpq": f"mpq/{BATCH}/patch-mounts.mpq",
            "sql_files": [own_sql, other_sql],
            "validation_report": report_rel,
        },
    )
    write_job(workspace_dirs["patch_jobs"], JOB_ID)  # 登记已丢

    result = artifacts.load_job_artifacts(JOB_ID)

    assert result.batch == BATCH
    assert [entry.path for entry in _by_kind(result, "sql")] == [own_sql]
    (mpq,) = _by_kind(result, "mpq")
    assert mpq.exists and mpq.path.endswith("patch-mounts.mpq")
    assert [entry.path for entry in _by_kind(result, "validation_report")] == [report_rel]
    assert len(_by_kind(result, "batch_meta")) == 3


def test_empty_artifacts_without_batch_returns_empty(workspace_dirs: dict[str, Path]) -> None:
    """登记丢失且批次报告也查不到时，清单为空、无批次。"""
    write_job(workspace_dirs["patch_jobs"], JOB_ID)

    result = artifacts.load_job_artifacts(JOB_ID)

    assert result.batch is None
    assert result.entries == []


def test_mpq_outside_batch_dir_infers_no_batch(workspace_dirs: dict[str, Path]) -> None:
    """MPQ 父目录不是批次命名时不推断批次，也不附带批次说明文件。"""
    mpq = _touch(workspace_dirs["root"], "mpq/archive/patch-mounts.mpq", "MPQ")
    write_job(workspace_dirs["patch_jobs"], JOB_ID, output={"mpq": mpq})

    result = artifacts.load_job_artifacts(JOB_ID)

    assert result.batch is None
    assert [entry.kind for entry in result.entries] == ["mpq"]
