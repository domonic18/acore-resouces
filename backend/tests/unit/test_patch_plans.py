"""补丁生成计划读取（app.patches.plans）单元测试：stored 快照与 live 现场重算两条路径。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from app.patches import plans
from app.patches.exporter import build_assets_json, build_dbc_plan, build_sql_plan
from app.patches.mount_builder import MountPatchBuilderError
from app.resources import store as resource_store
from app.schemas.patch import SqlPlan
from tests.factories import make_mount, write_job, write_resource_job

JOB_ID = "mount_0003"

DBC_PLAN_YAML: dict = {
    "source_dbc_dir": "data/wow-dbc/src/dbc",
    "output_dbc_dir": "workspace/patch-jobs/mount_0003/dbc",
    "plans": [
        {
            "dbc_file": "Spell.dbc",
            "operations": [
                {
                    "action": "add",
                    "record_id": 80001,
                    "reason": "新坐骑",
                    "fields": {"name": "测试"},
                }
            ],
        }
    ],
}
SQL_PLAN_YAML: dict = {
    "target_database": "acore_world",
    "output_sql_file": "mounts.sql",
    "tables": [{"name": "item_template", "operation": "insert", "records": [{"entry": 91000}]}],
}
ASSETS_JSON: dict = {"resource_type": "mount", "resource_id": 3, "exists": True}


def _write_plans(jobs_dir: Path, *, sql: bool = True, assets: bool = True) -> None:
    """按 dry-run 的落盘形态写 plans/ 目录（dbc-plan 必有，其余可选）。"""
    plans_dir = jobs_dir / JOB_ID / "plans"
    plans_dir.mkdir(parents=True)
    (plans_dir / "dbc-plan.yaml").write_text(yaml.safe_dump(DBC_PLAN_YAML), encoding="utf-8")
    if sql:
        (plans_dir / "sql-plan.yaml").write_text(yaml.safe_dump(SQL_PLAN_YAML), encoding="utf-8")
    if assets:
        (plans_dir / "assets.json").write_text(json.dumps(ASSETS_JSON), encoding="utf-8")


def test_load_stored_plans_rejects_path_traversal(workspace_dirs: dict[str, Path]) -> None:
    """非法任务 ID（路径穿越）按任务不存在处理。"""
    with pytest.raises(FileNotFoundError):
        plans.load_stored_plans("../etc")
    with pytest.raises(FileNotFoundError):
        plans.build_live_plans("../etc")


def test_load_stored_plans_without_dry_run_raises(workspace_dirs: dict[str, Path]) -> None:
    """任务存在但没跑过 dry-run 时明确提示，而不是返回空计划。"""
    write_job(workspace_dirs["patch_jobs"], JOB_ID)

    with pytest.raises(FileNotFoundError, match="尚未执行过 dry-run"):
        plans.load_stored_plans(JOB_ID)


def test_load_stored_plans_reads_all_files(workspace_dirs: dict[str, Path]) -> None:
    """stored 路径原样读回 dry-run 落盘的 DBC/SQL 计划与资源清单。"""
    _write_plans(workspace_dirs["patch_jobs"])

    result = plans.load_stored_plans(JOB_ID)

    assert result.job_id == JOB_ID
    assert result.source == "stored"
    assert result.dbc_plan.source_dbc_dir == "data/wow-dbc/src/dbc"
    assert result.dbc_plan.plans[0].operations[0].record_id == 80001
    assert result.sql_plan == SqlPlan(**SQL_PLAN_YAML)
    assert result.assets == ASSETS_JSON


def test_load_stored_plans_optional_files_default(workspace_dirs: dict[str, Path]) -> None:
    """sql-plan / assets 缺省时给出空计划与空清单，不报错。"""
    _write_plans(workspace_dirs["patch_jobs"], sql=False, assets=False)

    result = plans.load_stored_plans(JOB_ID)

    assert result.sql_plan == SqlPlan(target_database="", output_sql_file="")
    assert result.assets == {}


def test_build_live_plans_missing_job_raises(workspace_dirs: dict[str, Path]) -> None:
    """任务目录下没有 job.json 时按任务不存在处理。"""
    with pytest.raises(FileNotFoundError, match="不存在"):
        plans.build_live_plans(JOB_ID)


def test_build_live_plans_recomputes_from_truth_source(
    workspace_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """live 路径不读快照：计划与资源清单按当前资源现场重算。"""
    mount = make_mount(3, model_folder="TestMount", official_db={"name": "测试坐骑"})
    write_resource_job(workspace_dirs["patch_jobs"] / JOB_ID, mount)
    monkeypatch.setattr(resource_store, "load_resource", lambda _t, _i: mount)

    result = plans.build_live_plans(JOB_ID)

    assert result.job_id == JOB_ID
    assert result.source == "live"
    assert result.dbc_plan == build_dbc_plan(mount)
    assert result.sql_plan == build_sql_plan(mount)
    assert result.assets == build_assets_json(mount)


def test_build_live_plans_missing_resource_raises(
    workspace_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """job.json 引用的资源已被删除时抛 MountPatchBuilderError。"""
    write_resource_job(workspace_dirs["patch_jobs"] / JOB_ID, make_mount(3))
    monkeypatch.setattr(resource_store, "load_resource", lambda _t, _i: None)

    with pytest.raises(MountPatchBuilderError, match="已不存在"):
        plans.build_live_plans(JOB_ID)
