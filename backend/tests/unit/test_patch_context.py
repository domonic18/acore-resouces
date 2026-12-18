"""JobContext 构建、YAML 助手与模型目录名清理（app.patches.context）单元测试。

任务发现（find_jobs）的范围判定在 test_find_jobs.py；这里覆盖上下文构建的错误
路径、context_from_resource 的 manifest 合成/沿用语义与通用 IO 助手。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import settings
from app.patches import context
from app.patches.errors import MountPatchBuilderError
from app.patches.exporter import build_dbc_plan
from app.resources import store as resource_store
from app.schemas.resource import Mount
from tests.factories import make_mount, write_job, write_resource_job

JOB_ID = "mount_0003"


@pytest.fixture
def job_dir(tmp_path: Path) -> Path:
    path = tmp_path / "patch-jobs" / JOB_ID
    path.mkdir(parents=True)
    return path


@pytest.fixture
def mount() -> Mount:
    return make_mount(3, model_folder="TestMount", official_db={"name": "测试坐骑"})


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Northrend Flyer", "NorthrendFlyer"),
        ("__Double__Underscore__", "Double_Underscore"),
        ("  飞龙 Wing  ", "Wing"),
        ("死亡之翼 飞龙", "model"),
        ("", "model"),
    ],
)
def test_sanitize_model_folder(raw: str, expected: str) -> None:
    """去非 ASCII、空格与首尾下划线，连续下划线合一；清空后回落 model。"""
    assert context.sanitize_model_folder(raw) == expected


def test_yaml_round_trip_preserves_order_and_unicode(tmp_path: Path) -> None:
    """write_yaml 自动建父目录、保留键序与非 ASCII 字符；load_yaml 原样读回。"""
    target = tmp_path / "nested" / "dir" / "plan.yaml"
    data = {"名称": "测试坐骑", "b": 1, "a": [1, 2]}

    context.write_yaml(target, data)

    text = target.read_text(encoding="utf-8")
    assert "名称: 测试坐骑" in text
    assert text.index("名称") < text.index("b: 1") < text.index("a:")
    assert context.load_yaml(target) == data


def test_load_yaml_empty_file_returns_empty_dict(tmp_path: Path) -> None:
    empty = tmp_path / "empty.yaml"
    empty.write_text("", encoding="utf-8")

    assert context.load_yaml(empty) == {}


def test_ensure_sql_symlink_creates_link_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """软链接不存在时创建并提示；已存在时静默返回。"""
    real = tmp_path / "acore" / "updates"
    real.mkdir(parents=True)
    link = tmp_path / "data" / "sql" / "azerothcore-updates"
    monkeypatch.setattr(settings, "sql_updates_link_dir", link)
    monkeypatch.setattr(settings, "acore_sql_updates_dir", real)

    context.ensure_sql_symlink()
    context.ensure_sql_symlink()

    assert link.is_symlink()
    assert link.resolve() == real.resolve()
    assert capsys.readouterr().out.count("创建软链接") == 1


def test_ensure_sql_symlink_requires_configured_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """未配置 AzerothCore updates 目录时报配置错误，而不是创建悬空链接。"""
    monkeypatch.setattr(settings, "sql_updates_link_dir", tmp_path / "link")
    monkeypatch.setattr(settings, "acore_sql_updates_dir", None)

    with pytest.raises(FileNotFoundError, match="未配置"):
        context.ensure_sql_symlink()


def test_ensure_sql_symlink_requires_existing_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """配置的目录在磁盘上不存在时报路径错误。"""
    monkeypatch.setattr(settings, "sql_updates_link_dir", tmp_path / "link")
    monkeypatch.setattr(settings, "acore_sql_updates_dir", tmp_path / "missing")

    with pytest.raises(FileNotFoundError, match="不存在"):
        context.ensure_sql_symlink()


def test_build_job_context_missing_job_json(job_dir: Path) -> None:
    """目录里没有 job.json：报「缺少」。"""
    with pytest.raises(MountPatchBuilderError, match="缺少"):
        context.build_job_context(job_dir)


def test_build_job_context_corrupt_job_json(job_dir: Path) -> None:
    """job.json 不是合法 JSON：报「损坏」，与缺失区分开。"""
    (job_dir / "job.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(MountPatchBuilderError, match="损坏"):
        context.build_job_context(job_dir)


def test_build_job_context_type_mismatch(
    job_dir: Path, mount: Mount, monkeypatch: pytest.MonkeyPatch
) -> None:
    """job.json 登记的资源类型与实际资源不符时拒绝构建。"""
    write_job(job_dir.parent, JOB_ID, resource_type="pet", resource_id=3)
    monkeypatch.setattr(resource_store, "load_resource", lambda _t, _i: mount)

    with pytest.raises(MountPatchBuilderError, match="资源类型不匹配"):
        context.build_job_context(job_dir)


def test_context_from_resource_synthesizes_manifest_without_job_json(
    job_dir: Path, mount: Mount
) -> None:
    """发布构建以 YAML 阵容为输入：缺 job.json 时合成最小 manifest。"""
    ctx = context.context_from_resource(mount, job_dir)

    assert ctx.job_id == JOB_ID
    assert ctx.manifest == {"job_id": JOB_ID, "status": "requested"}
    assert ctx.resource is mount
    assert ctx.dbc_plan == build_dbc_plan(mount)


def test_context_from_resource_reuses_existing_manifest(job_dir: Path, mount: Mount) -> None:
    """已有 job.json 则沿用其状态与产物登记，供报告/状态回写继续使用。"""
    write_resource_job(
        job_dir, mount, status="generated", artifacts={"output": {"sql_files": ["x.sql"]}}
    )

    ctx = context.context_from_resource(mount, job_dir)

    assert ctx.job_id == JOB_ID
    assert ctx.manifest["status"] == "generated"
    assert ctx.manifest["artifacts"]["output"]["sql_files"] == ["x.sql"]


def test_context_from_resource_corrupt_job_json_raises(job_dir: Path, mount: Mount) -> None:
    """顶层不是 JSON 对象的 job.json 视为损坏，不能被合成 manifest 掩盖。"""
    (job_dir / "job.json").write_text("[]", encoding="utf-8")

    with pytest.raises(MountPatchBuilderError, match="损坏"):
        context.context_from_resource(mount, job_dir)
