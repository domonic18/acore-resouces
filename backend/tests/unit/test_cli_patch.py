"""patch CLI 的发布 / 调试 SQL 导入 / 阵容查询命令单元测试（服务层全部打桩）。"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from app.cli import patch as patch_cli
from app.cli.patch import _common, lifecycle, release
from app.patches.db_applier import DbApplyError, JobApplyReport
from app.patches.lineup import LineupExclusion, LineupSnapshot
from app.patches.mount_builder import (
    BuildOptions,
    DbcConflictError,
    MountPatchBuilderError,
    ReleasePreflightError,
)
from app.patches.publisher import PatchPublisherError
from app.schemas.patch import DbcPlan, MountPatchPreviewOut, PatchJobManifest, PreviewIssue, SqlPlan
from app.schemas.resource import AddedStatus, DebugStatus, Mount
from tests.factories import make_mount

runner = CliRunner()


def _mount(mount_id: int, *, debug: DebugStatus, added: AddedStatus) -> Mount:
    return make_mount(
        mount_id,
        debug_status=debug,
        added_status=added,
        official_db={"name": f"坐骑{mount_id}"},
        db={"item_template": {"entry": 90000 + mount_id}},
    )


def _stdout_json(result: Any) -> dict[str, Any]:
    return json.loads(result.stdout)


# ------------------------------------------------------------------ export


def _preview(*issues: PreviewIssue) -> MountPatchPreviewOut:
    return MountPatchPreviewOut(
        resource_type="mount",
        resource_id=1,
        resource_name="坐骑1",
        model_folder="Mount1",
        dbc_plan=DbcPlan(source_dbc_dir="", output_dbc_dir="", plans=[]),
        sql_plan=SqlPlan(target_database="", output_sql_file="", tables=[]),
        assets={"resource_type": "mount", "resource_id": 1, "model_folder": "Mount1"},
        issues=list(issues),
        ready=not any(issue.severity == "error" for issue in issues),
    )


def _manifest(job_id: str = "mount_0001") -> PatchJobManifest:
    return PatchJobManifest(
        job_id=job_id,
        created_at="2026-12-22T00:00:00+00:00",
        created_by="system",
        resource_type="mount",
        resource_id=1,
        resource_name="坐骑1",
        resource_model_folder="Mount1",
        status="requested",
    )


_EXPORT_ISSUES = (
    PreviewIssue(severity="error", code="missing_required_field", message="必填字段未填写：模型"),
    PreviewIssue(severity="warning", code="dbc_record_exists", message="Item.dbc #90001 已存在"),
)


def _stub_export(
    monkeypatch: pytest.MonkeyPatch, created: list[str], *issues: PreviewIssue
) -> None:
    mount = _mount(1, debug=DebugStatus.PENDING, added=AddedStatus.NOT_ADDED)
    monkeypatch.setattr(lifecycle, "resolve_patch_resource", lambda *_args: mount)
    monkeypatch.setattr(lifecycle, "build_patch_preview", lambda _resource: _preview(*issues))
    monkeypatch.setattr(
        lifecycle,
        "create_patch_job",
        lambda resource_type, resource_id: (
            created.append(f"{resource_type}_{resource_id}") or _manifest()
        ),
    )


def test_export_preflight_errors_block_with_exit_4(monkeypatch: pytest.MonkeyPatch) -> None:
    """error 级预检问题阻止创建任务（exit 4），--force 放行并把问题带进输出。"""
    created: list[str] = []
    _stub_export(monkeypatch, created, *_EXPORT_ISSUES)

    result = runner.invoke(patch_cli.app, ["export", "--id", "1", "--json"])
    assert result.exit_code == 4
    payload = _stdout_json(result)
    assert payload["ok"] is False and payload["exit_code"] == 4
    assert [issue["code"] for issue in payload["issues"]] == ["missing_required_field"]
    assert "--force" in payload["hint"]
    assert created == []

    plain = runner.invoke(patch_cli.app, ["export", "--id", "1"])
    assert plain.exit_code == 4
    assert "必填字段未填写" in plain.output and "--force" in plain.output
    assert created == []

    result = runner.invoke(patch_cli.app, ["export", "--id", "1", "--force", "--json"])
    assert result.exit_code == 0
    payload = _stdout_json(result)
    assert payload["ok"] is True and payload["job_id"] == "mount_0001"
    assert payload["forced"] is True and payload["preflight"]["ready"] is False
    assert [issue["code"] for issue in payload["preflight"]["errors"]] == ["missing_required_field"]
    assert [issue["code"] for issue in payload["preflight"]["warnings"]] == ["dbc_record_exists"]
    assert created == ["mount_1"]


def test_export_ready_with_warnings_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    """warning 级问题不阻断：任务照常创建，警告在文本模式下黄字列出。"""
    created: list[str] = []
    _stub_export(monkeypatch, created, _EXPORT_ISSUES[1])

    result = runner.invoke(patch_cli.app, ["export", "--id", "1", "--json"])
    assert result.exit_code == 0
    payload = _stdout_json(result)
    assert payload["forced"] is False and payload["preflight"]["ready"] is True
    assert payload["preflight"]["errors"] == []
    assert len(payload["preflight"]["warnings"]) == 1

    result = runner.invoke(patch_cli.app, ["export", "--id", "1"])
    assert result.exit_code == 0
    assert "已创建补丁任务: mount_0001" in result.output
    assert "预检警告 1 条" in result.output and "Item.dbc #90001" in result.output


def test_export_unknown_resource_exit_1(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(resource_type: str, resource_id: int) -> Mount:
        raise ValueError(f"未找到 {resource_type} ID={resource_id}")

    monkeypatch.setattr(lifecycle, "resolve_patch_resource", _raise)
    result = runner.invoke(patch_cli.app, ["export", "--id", "9999", "--json"])
    assert result.exit_code == 1
    assert "9999" in _stdout_json(result)["error"]


# ------------------------------------------------------------------ build


def test_split_job_ids_accepts_commas_and_repeats() -> None:
    assert _common._split_job_ids(None) is None
    assert _common._split_job_ids(["mount_0001,mount_0002", " mount_0003 "]) == [
        "mount_0001",
        "mount_0002",
        "mount_0003",
    ]
    assert _common._split_job_ids(["", ","]) is None


def test_build_release_dry_run_json_keeps_stdout_pure(monkeypatch: pytest.MonkeyPatch) -> None:
    """--json：进度流转 stderr，stdout 只有结果 JSON；参数原样传到服务层。"""
    seen: dict[str, Any] = {}

    def _fake_build(options: BuildOptions) -> dict[str, Any]:
        seen.update(dataclasses.asdict(options))
        # 模拟服务层 build_log.log 的 stdout 进度流
        sys.stdout.write("进度：计算 DBC 修剪计划...\n")
        return {
            "jobs": ["mount_0001"],
            "mode": "production",
            "dry_run": True,
            "release_plan_path": "/tmp/release-plan.json",
            "plan": {"lineup_shrink": ["mount_0385"], "dbc_prune": {}, "module_cleanup": {}},
        }

    monkeypatch.setattr(lifecycle, "build_mount_patches", _fake_build)

    result = runner.invoke(
        patch_cli.app,
        ["build", "--release", "--dry-run", "--accept-lineup-shrink", "--json"],
    )

    assert result.exit_code == 0
    payload = _stdout_json(result)
    assert payload["ok"] is True and payload["mode"] == "production" and payload["dry_run"] is True
    assert payload["release_plan_path"] == "/tmp/release-plan.json"
    assert "进度" not in result.stdout and "进度" in result.stderr
    assert (
        seen["release"] is True and seen["accept_lineup_shrink"] is True and seen["dry_run"] is True
    )
    assert seen["job_ids"] is None


def test_build_release_preflight_exit_3_with_shrink(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(_options: BuildOptions) -> dict[str, Any]:
        raise ReleasePreflightError("现役补丁含非阵容 job：mount_0385", shrink=["mount_0385"])

    monkeypatch.setattr(lifecycle, "build_mount_patches", _raise)

    result = runner.invoke(patch_cli.app, ["build", "--release", "--json"])
    assert result.exit_code == 3
    payload = _stdout_json(result)
    assert payload["ok"] is False and payload["exit_code"] == 3
    assert payload["lineup_shrink"] == ["mount_0385"]
    assert "--accept-lineup-shrink" in payload["hint"]

    plain = runner.invoke(patch_cli.app, ["build", "--release"])
    assert plain.exit_code == 3
    assert "mount_0385" in plain.output and "--accept-lineup-shrink" in plain.output


def test_build_conflict_exit_2_and_generic_exit_1(monkeypatch: pytest.MonkeyPatch) -> None:
    def _conflict(_options: BuildOptions) -> dict[str, Any]:
        raise DbcConflictError("存在 DBC ID 冲突，停止构建。", job_ids=["mount_0002"])

    monkeypatch.setattr(lifecycle, "build_mount_patches", _conflict)
    result = runner.invoke(patch_cli.app, ["build", "--jobs", "mount_0002", "--json"])
    assert result.exit_code == 2
    assert _stdout_json(result)["job_ids"] == ["mount_0002"]

    def _generic(_options: BuildOptions) -> dict[str, Any]:
        raise MountPatchBuilderError("boom")

    monkeypatch.setattr(lifecycle, "build_mount_patches", _generic)
    result = runner.invoke(patch_cli.app, ["build", "--all-requested", "--json"])
    assert result.exit_code == 1
    assert _stdout_json(result)["error"] == "boom"


def test_build_requires_scope_or_release() -> None:
    result = runner.invoke(patch_cli.app, ["build", "--json"])
    assert result.exit_code == 1
    assert "--release" in _stdout_json(result)["error"]


def test_build_passes_split_job_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def _fake_build(options: BuildOptions) -> dict[str, Any]:
        seen.update(dataclasses.asdict(options))
        return {
            "jobs": options.job_ids,
            "sql_files": [],
            "mpq_path": "/x.mpq",
            "report_path": "/r.json",
            "audit_path": "/a.json",
            "dry_run": True,
            "mode": "staging",
        }

    monkeypatch.setattr(lifecycle, "build_mount_patches", _fake_build)
    result = runner.invoke(patch_cli.app, ["build", "--jobs", "mount_0001,mount_0002", "--json"])
    assert result.exit_code == 0
    assert seen["job_ids"] == ["mount_0001", "mount_0002"]
    assert _stdout_json(result)["mode"] == "staging"


# ------------------------------------------------------------------ publish


def test_publish_refusal_emits_json_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(**_kwargs: Any) -> dict[str, Any]:
        raise PatchPublisherError(
            "以下批次不是发布构建（mode=staging），拒绝发布：b1。请 patch build --release"
        )

    monkeypatch.setattr(lifecycle, "publish_patches", _raise)
    result = runner.invoke(patch_cli.app, ["publish", "--batch", "b1", "--json"])
    assert result.exit_code == 1
    payload = _stdout_json(result)
    assert payload["ok"] is False and "patch build --release" in payload["error"]

    captured: list[dict[str, Any]] = []

    def _capture(**kwargs: Any) -> dict[str, Any]:
        captured.append(kwargs)
        return {"archived": [], "published": [], "preview": [], "skipped": []}

    monkeypatch.setattr(lifecycle, "publish_patches", _capture)
    result = runner.invoke(patch_cli.app, ["publish", "--json"])
    assert result.exit_code == 0 and _stdout_json(result)["ok"] is True
    # 缺省编号钉住正式槽位：正式补丁统一 5 号，同名覆盖旧 5
    assert captured[0]["start_number"] == 5


# ------------------------------------------------------------------ db-apply


def test_db_apply_job_revert_dry_run_json(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def _fake_apply(job_id: str, *, revert: bool, dry_run: bool) -> JobApplyReport:
        seen.update(job_id=job_id, revert=revert, dry_run=dry_run)
        return JobApplyReport(
            job_id=job_id,
            revert=revert,
            dry_run=dry_run,
            files=[(Path("/jobs/mount_0001/sql/0001_mount_loot.sql"), ["DELETE FROM `x`;"])],
        )

    monkeypatch.setattr(release, "apply_job_sql", _fake_apply)
    result = runner.invoke(patch_cli.app, ["db-apply", "--job", "mount_0001", "--revert", "--json"])

    assert result.exit_code == 0
    assert seen == {"job_id": "mount_0001", "revert": True, "dry_run": True}
    payload = _stdout_json(result)
    assert payload["ok"] is True and payload["action"] == "revert" and payload["dry_run"] is True
    assert payload["files"] == [
        {"path": "/jobs/mount_0001/sql/0001_mount_loot.sql", "statements": ["DELETE FROM `x`;"]}
    ]

    plain = runner.invoke(patch_cli.app, ["db-apply", "--job", "mount_0001", "--revert"])
    assert plain.exit_code == 0
    assert "回滚" in plain.output and "DELETE FROM `x`;" in plain.output


def test_db_apply_job_execute_failure_exits_1(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        release,
        "apply_job_sql",
        lambda job_id, *, revert, dry_run: JobApplyReport(
            job_id=job_id,
            revert=revert,
            dry_run=dry_run,
            files=[(Path("/0001_mount_add.sql"), [])],
            failed=[(Path("/0001_mount_add.sql"), "ERROR 1064")],
        ),
    )
    result = runner.invoke(
        patch_cli.app, ["db-apply", "--job", "mount_0001", "--execute", "--json"]
    )
    assert result.exit_code == 1
    payload = _stdout_json(result)
    assert payload["ok"] is False and payload["action"] == "import"
    assert payload["failed"] == [{"path": "/0001_mount_add.sql", "error": "ERROR 1064"}]


def test_db_apply_job_error_and_option_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(job_id: str, *, revert: bool, dry_run: bool) -> JobApplyReport:
        raise DbApplyError(f"非法任务 ID：{job_id!r}")

    monkeypatch.setattr(release, "apply_job_sql", _raise)
    result = runner.invoke(patch_cli.app, ["db-apply", "--job", "../x", "--json"])
    assert result.exit_code == 1
    assert "非法任务 ID" in _stdout_json(result)["error"]

    result = runner.invoke(patch_cli.app, ["db-apply", "--revert"])
    assert result.exit_code == 1 and "--job" in result.output

    result = runner.invoke(patch_cli.app, ["db-apply", "--job", "mount_0001", "--id", "1"])
    assert result.exit_code == 1 and "互斥" in result.output


# ------------------------------------------------------------------ lineup / status


def test_lineup_json_and_text(monkeypatch: pytest.MonkeyPatch) -> None:
    in_mount = _mount(1, debug=DebugStatus.PASSED, added=AddedStatus.TESTING)
    snapshot = LineupSnapshot(
        resources=(in_mount,),
        excluded=(
            LineupExclusion(
                job_id="mount_0002",
                resource_id=2,
                name="坐骑2",
                stage="retired",
                reason="调试通过但未添加（added_status=not_added）",
            ),
        ),
    )
    monkeypatch.setattr(release, "derive_lineup", lambda: snapshot)

    result = runner.invoke(patch_cli.app, ["lineup", "--json"])
    assert result.exit_code == 0
    payload = _stdout_json(result)
    assert payload["ok"] is True and payload["count"] == 1
    assert payload["lineup"][0]["job_id"] == "mount_0001"
    assert payload["lineup"][0]["stage"] == "testing"
    assert payload["excluded"][0]["reason"].startswith("调试通过但未添加")

    result = runner.invoke(patch_cli.app, ["lineup", "--excluded"])
    assert result.exit_code == 0
    assert "mount_0001" in result.output and "mount_0002" in result.output
    assert "已下架" in result.output


def test_status_json_and_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    status = {"resource_id": 467, "job_id": "mount_0467", "in_lineup": True}
    monkeypatch.setattr(release, "collect_mount_status", lambda resource_id: status)
    result = runner.invoke(patch_cli.app, ["status", "--id", "467", "--json"])
    assert result.exit_code == 0
    assert _stdout_json(result) == {"ok": True, **status}

    def _raise(resource_id: int) -> dict[str, Any]:
        raise LookupError(f"未找到 mount ID={resource_id}")

    monkeypatch.setattr(release, "collect_mount_status", _raise)
    result = runner.invoke(patch_cli.app, ["status", "--id", "9999", "--json"])
    assert result.exit_code == 1
    assert "9999" in _stdout_json(result)["error"]
