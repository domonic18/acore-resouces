"""补丁任务只读 API 集成测试。

补丁制作（创建 / 构建 / 发布 / 清理 / 任务增删）统一由 Agent 经 CLI 执行，
HTTP 面只保留读接口；任务记录由测试直接落 job.json 构造。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client() -> TestClient:
    """FastAPI 测试客户端。"""
    return TestClient(app)


@pytest.fixture
def patch_jobs_dir(workspace_dirs: dict[str, Path]) -> Path:
    """任务目录由 workspace_dirs 指向临时目录。"""
    return workspace_dirs["patch_jobs"]


@pytest.fixture
def audit_env(workspace_dirs: dict[str, Path]) -> Path:
    """审计服务的报告/MPQ/任务目录由 workspace_dirs 指向临时目录；返回工作区根。"""
    return workspace_dirs["root"]


def _write_job(patch_jobs_dir: Path, job_id: str, **overrides: Any) -> None:
    """落一份 requested 状态的任务记录。"""
    record: dict[str, Any] = {
        "job_id": job_id,
        "created_at": "2026-01-01T12:00:00+00:00",
        "created_by": "test",
        "resource_type": "mount",
        "resource_id": int(job_id.split("_")[1]),
        "resource_name": "集成测试坐骑",
        "resource_model_folder": "integration_mount",
        "status": "requested",
        "artifacts": {"output": {}},
    }
    record.update(overrides)
    job_dir = patch_jobs_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "job.json").write_text(
        json.dumps(record, ensure_ascii=False),
        encoding="utf-8",
    )


def _write_audit_env(tmp_path: Path, *, with_audit: bool = True) -> None:
    """构造带审计切片的批次报告与任务记录。"""
    report = {
        "generated_at": "2026-01-01T12:00:00+00:00",
        "batch": "20260101_120000",
        "job_ids": ["mount_0003"],
        "jobs": [
            {"job_id": "mount_0003", "resource_name": "审计测试", "model_folder": "audit_mount"}
        ],
        "dbc": [
            {
                "dbc_file": "Spell.dbc",
                "record_id": 80000,
                "job_id": "mount_0003",
                "action": "add",
                "action_taken": "added",
                "before": None,
                "after": {"ID": 80000},
            }
        ],
        "sql": [
            {
                "job_id": "mount_0003",
                "output_sql_file": "data/sql/mounts/0003_x/0003_mount_add.sql",
                "status": "written",
                "tables": [
                    {"name": "item_template", "operation": "insert", "records": [{"entry": 91000}]}
                ],
            }
        ],
        "mpq": {
            "batch": "20260101_120000",
            "path": "patch-mounts.mpq",
            "obfuscation": "none",
            "file_count": 1,
            "counts_by_kind": {"dbc": 1},
            "files": [
                {
                    "path": "DBFilesClient/Spell.dbc",
                    "size_bytes": 10,
                    "sha256": "aaa",
                    "kind": "dbc",
                }
            ],
            "diff": None,
        },
    }
    report_dir = tmp_path / "reports" / "20260101_120000"
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "audit-report.json").write_text(
        json.dumps(report, ensure_ascii=False), encoding="utf-8"
    )

    output: dict = {"sql_files": ["data/sql/mounts/0003_x/0003_mount_add.sql"]}
    if with_audit:
        output["audit"] = "reports/20260101_120000/audit-report.json"
    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "job.json").write_text(
        json.dumps(
            {
                "job_id": "mount_0003",
                "resource_type": "mount",
                "resource_id": 3,
                "resource_name": "审计测试",
                "resource_model_folder": "audit_mount",
                "status": "generated",
                "artifacts": {"output": output},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_get_patch_job_audit(client: TestClient, audit_env: Path) -> None:
    """测试获取任务审计切片。"""
    _write_audit_env(audit_env)

    response = client.get("/api/patches/mount_0003/audit")
    assert response.status_code == 200

    data = response.json()
    assert data["job_id"] == "mount_0003"
    assert data["resource_name"] == "审计测试"
    assert data["report"]["batch"] == "20260101_120000"
    assert data["dbc"][0]["after"]["ID"] == 80000
    assert data["sql"]["status"] == "written"
    assert data["mpq"]["obfuscation"] == "none"


def test_get_patch_job_audit_not_found(client: TestClient, audit_env: Path) -> None:
    """测试获取不存在任务的审计返回 404。"""
    assert client.get("/api/patches/mount_9999/audit").status_code == 404


def test_get_patch_job_audit_legacy_job(client: TestClient, audit_env: Path) -> None:
    """审计功能上线前构建的任务（无 audit 路径）返回 404 且提示明确。"""
    _write_audit_env(audit_env, with_audit=False)

    response = client.get("/api/patches/mount_0003/audit")
    assert response.status_code == 404
    assert "审计功能上线前" in response.json()["detail"]


def test_patch_api_surface_is_read_only() -> None:
    """HTTP 面不再暴露补丁制作写接口（统一由 Agent 经 CLI 执行）。

    以 OpenAPI 为准：/api/patches 下不得出现任何 POST / PUT / DELETE。
    不用请求探测——GET 回退路由（SPA）会把未知 GET 路径吞成 200。
    """
    paths = app.openapi()["paths"]
    removed = {
        "/api/patches/export-request",
        "/api/patches/build",
        "/api/patches/build/status",
        "/api/patches/publish",
        "/api/patches/clean",
        "/api/patches/preview/batch",
        "/api/patches/batches/{batch_id}",
    }
    assert removed.isdisjoint(paths)
    for path, operations in paths.items():
        if path.startswith("/api/patches"):
            assert set(operations) == {"get"}, path


def test_get_patch_job(client: TestClient, patch_jobs_dir: Path) -> None:
    """测试获取单个补丁任务。"""
    _write_job(patch_jobs_dir, "mount_0003")

    response = client.get("/api/patches/mount_0003")
    assert response.status_code == 200

    data = response.json()
    assert data["job_id"] == "mount_0003"
    assert data["status"] == "requested"


def test_get_patch_job_not_found(client: TestClient, patch_jobs_dir: Path) -> None:
    """测试获取不存在的任务返回 404。"""
    response = client.get("/api/patches/not-exist")
    assert response.status_code == 404


def test_list_patch_jobs(client: TestClient, patch_jobs_dir: Path) -> None:
    """测试列出补丁任务并过滤。"""
    _write_job(patch_jobs_dir, "mount_0003")
    _write_job(patch_jobs_dir, "mount_0004", status="generated")

    response = client.get("/api/patches?resource_type=mount&status=requested")
    assert response.status_code == 200

    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["job_id"] == "mount_0003"


def test_list_patch_jobs_by_resource_id(client: TestClient, patch_jobs_dir: Path) -> None:
    """测试按 resource_id 过滤。"""
    _write_job(patch_jobs_dir, "mount_0003")
    _write_job(patch_jobs_dir, "mount_0004")

    response = client.get("/api/patches?resource_id=3")
    assert response.status_code == 200

    data = response.json()
    assert [j["resource_id"] for j in data["items"]] == [3]


def test_list_patch_jobs_real_shaped_job(client: TestClient, patch_jobs_dir: Path) -> None:
    """回归：builder 裸写的 job.json（sql_files 为列表）必须能被列出。"""
    job_dir = patch_jobs_dir / "mount_0003"
    job_dir.mkdir(parents=True)
    job_dir.joinpath("job.json").write_text(
        json.dumps(
            {
                "job_id": "mount_0003",
                "created_at": "2026-09-03T00:04:42.819016+00:00",
                "created_by": "system",
                "resource_type": "mount",
                "resource_id": 3,
                "resource_name": "阿尔登韦德雄鹿",
                "resource_model_folder": "ardenwealdstagmount",
                "status": "generated",
                "updated_at": "2026-09-06T01:19:51.890650+00:00",
                "artifacts": {
                    "output": {
                        "dbc_dir": "data/wow-dbc/src/dbc",
                        "sql_files": ["data/sql/azerothcore-updates/mounts/0003_x/a.sql"],
                        "mpq": "workspace/mpq/20260906_011935/patch-mounts.mpq",
                        "validation_report": "workspace/reports/20260906_011935/"
                        "validation-report.json",
                    }
                },
                "completed_at": "2026-09-06T01:19:51.890650+00:00",
                "summary": "处理 127 个坐骑",
            }
        ),
        encoding="utf-8",
    )

    response = client.get("/api/patches")
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["job_id"] == "mount_0003"


def test_list_patch_batches(client: TestClient, patch_jobs_dir: Path) -> None:
    """按批次聚合：已构建任务归入产物批次，未构建任务归入 pending 伪批次。"""
    _write_job(patch_jobs_dir, "mount_0003")
    _write_job(
        patch_jobs_dir,
        "mount_0004",
        status="generated",
        artifacts={"output": {"mpq": "workspace/mpq/20260101_120000/patch-mounts.mpq"}},
    )

    response = client.get("/api/patches/batches")
    assert response.status_code == 200
    batches = {b["batch_id"]: b for b in response.json()["items"]}
    assert [j["job_id"] for j in batches["pending"]["jobs"]] == ["mount_0003"]
    assert [j["job_id"] for j in batches["20260101_120000"]["jobs"]] == ["mount_0004"]


def _write_compare_reports(tmp_path: Path) -> None:
    """落两批审计报告供对比端点使用。"""

    def _report(batch: str, files: list[dict[str, str]], job_ids: list[str]) -> None:
        report_dir = tmp_path / "reports" / batch
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "audit-report.json").write_text(
            json.dumps(
                {
                    "batch": batch,
                    "generated_at": "2026-11-24T00:00:00+00:00",
                    "job_ids": job_ids,
                    "jobs": [
                        {"job_id": j, "resource_name": f"坐骑{j}", "model_folder": "test"}
                        for j in job_ids
                    ],
                    "mpq": {"files": files},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    _report(
        "20261120_100000",
        [
            {"path": "DBC/Mount.dbc", "sha256": "aaa"},
            {"path": "DBC/Spell.dbc", "sha256": "bbb"},
        ],
        ["mount_0001", "mount_0002"],
    )
    _report(
        "20261122_100000",
        [
            {"path": "DBC/Mount.dbc", "sha256": "ccc"},
            {"path": "DBC/Spell.dbc", "sha256": "bbb"},
        ],
        ["mount_0002", "mount_0003"],
    )


def test_compare_batches(client: TestClient, audit_env: Path) -> None:
    """任选两批次对比：文件/坐骑差异与审计报告一致。"""
    _write_compare_reports(audit_env)

    response = client.get("/api/patches/batches/20261120_100000/compare?against=20261122_100000")
    assert response.status_code == 200
    data = response.json()
    assert data["files_added"] == []
    assert data["files_removed"] == []
    assert [e["path"] for e in data["files_replaced"]] == ["DBC/Mount.dbc"]
    assert data["files_unchanged_count"] == 1
    assert [j["job_id"] for j in data["jobs_added"]] == ["mount_0003"]
    assert [j["job_id"] for j in data["jobs_removed"]] == ["mount_0001"]
    assert [j["job_id"] for j in data["jobs_common"]] == ["mount_0002"]


def test_compare_batches_same_batch(client: TestClient, audit_env: Path) -> None:
    """同批对比返回 400。"""
    _write_compare_reports(audit_env)
    response = client.get("/api/patches/batches/20261120_100000/compare?against=20261120_100000")
    assert response.status_code == 400


def test_compare_batches_missing_report(client: TestClient, audit_env: Path) -> None:
    """任一批次缺审计报告返回 404。"""
    _write_compare_reports(audit_env)
    response = client.get("/api/patches/batches/20261120_100000/compare?against=20261125_000000")
    assert response.status_code == 404
