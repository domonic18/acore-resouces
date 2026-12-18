"""发布流水线（``patch build --release``）与调试/发布 SQL 分流的单元测试。

全链路在临时目录内闭环：临时 wow-dbc（按注册 schema 构造的小表）、临时模块
mounts/、临时 patch-jobs 与 dist；MPQ 打包与 changelog 用桩替代，自动修剪置空。
"""

from __future__ import annotations

import json
import struct
import warnings
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import app.patches.mount_builder as mpb
from app.core.config import settings
from app.patches.dbc_merge import RetiredRows
from app.patches.mount_builder import _builder, _prune, _release, _reports, _sql
from app.resources import changelog, store
from app.schemas.resource import AddedStatus, DebugStatus, Mount
from tests.unit.test_patch_prune import _mount
from wow_dbc_tool import DBCFile
from wow_dbc_tool.schema.registry import SchemaRegistry

_TABLES = ("CreatureModelData.dbc", "CreatureDisplayInfo.dbc", "Spell.dbc", "Item.dbc")


class _NoPublisherArchives:
    """无发行方档案的客户端状态：修剪计划不需要剔除任何行。"""

    def resolve_dbc_copies(self, table_name: str, *, scope: str = "publisher") -> list[Any]:
        return []


@dataclass
class _Env:
    root: Path
    dbc_dir: Path
    sql_mounts: Path
    jobs_dir: Path
    mpq_dir: Path
    reports_dir: Path
    dist_dir: Path
    backups_dir: Path
    mounts: list[Mount] = field(default_factory=list)
    mpq_calls: list[dict[str, Any]] = field(default_factory=list)
    retired_seen: dict[str, list[int]] = field(default_factory=dict)
    pruned_batches: list[str] = field(default_factory=list)


def _write_dbc(path: Path, rows: list[dict[str, Any]]) -> None:
    """按注册 schema 写出一个 DBC 文件——apply_dbc_operations 需要真实表结构。"""
    schema = SchemaRegistry.get(path.name)
    assert schema is not None, path.name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<4sIIII", b"WDBC", 0, len(schema), 4 * len(schema), 1) + b"\x00")
    dbc = DBCFile(path)
    dbc.load()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        for row in rows:
            dbc.add(**row)
    dbc.save(path)


def _ids(path: Path) -> list[int]:
    dbc = DBCFile(path)
    dbc.load()
    return [int(record.get("ID")) for record in dbc.records]


def _snapshot(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


def _fake_build_mpq(env: _Env):
    def _build(
        request: mpb.MpqBuildRequest, *, dry_run: bool = False
    ) -> tuple[Path, dict[str, list[Path]], dict[str, Any]]:
        contexts, sql_files = request.contexts, request.sql_files
        mode, obfuscation = request.mode, request.obfuscation
        manifest_extra, retired_auto = request.manifest_extra, request.retired_auto
        batch = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        batch_dir = env.mpq_dir / batch
        batch_dir.mkdir(parents=True, exist_ok=True)
        env.mpq_calls.append(
            {
                "mode": mode,
                "manifest_extra": manifest_extra,
                "obfuscation": obfuscation,
                "jobs": [ctx.job_id for ctx in contexts],
                "sql_files": list(sql_files),
            }
        )
        env.retired_seen = {
            table: sorted(RetiredRows.load(auto=retired_auto).for_table(table)) for table in _TABLES
        }
        manifest = {
            "batch": batch,
            "mpq": "patch-mounts.mpq",
            "mode": mode,
            "obfuscation": obfuscation,
            "jobs": [ctx.job_id for ctx in contexts],
            "files": [],
            **(manifest_extra or {}),
        }
        (batch_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
        )
        return batch_dir / "patch-mounts.mpq", {ctx.job_id: [] for ctx in contexts}, manifest

    return _build


def _write_job_json(job_dir: Path, resource: Mount) -> None:
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "job.json").write_text(
        json.dumps(
            {
                "job_id": job_dir.name,
                "resource_type": resource.resource_type,
                "resource_id": resource.id,
                "resource_name": resource.official_db.name,
                "status": "requested",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Env:
    """隔离的发布环境：阵容 1/2，阵容外 3（调试不通过）/ 4（已下架）。"""
    env = _Env(
        root=tmp_path,
        dbc_dir=tmp_path / "data" / "wow-dbc" / "src" / "dbc",
        sql_mounts=tmp_path / "data" / "sql" / "azerothcore-updates" / "mounts",
        jobs_dir=tmp_path / "workspace" / "patch-jobs",
        mpq_dir=tmp_path / "workspace" / "mpq",
        reports_dir=tmp_path / "workspace" / "reports",
        dist_dir=tmp_path / "workspace" / "dist",
        backups_dir=tmp_path / "deploy" / "data" / "backups",
    )
    env.mounts = [
        _mount(
            1, model_folder="alpha", cmd_id=104001, cdi_id=140001, spell_id=80001, item_id=91001
        ),
        _mount(2, model_folder="beta", cmd_id=104002, cdi_id=140002, spell_id=80002, item_id=91002),
        _mount(
            3, model_folder="gamma", cmd_id=104003, cdi_id=140003, spell_id=80003, item_id=91003
        ).model_copy(update={"debug_status": DebugStatus.FAILED}),
        _mount(
            4,
            model_folder="delta",
            cmd_id=104004,
            cdi_id=140004,
            spell_id=80004,
            item_id=91004,
            added=AddedStatus.NOT_ADDED,
        ),
    ]
    by_id = {mount.id: mount for mount in env.mounts}
    monkeypatch.setattr(store, "list_resources", lambda kind: list(env.mounts))
    monkeypatch.setattr(store, "load_resource", lambda kind, rid: by_id.get(rid))
    monkeypatch.setattr("app.patches.exporter.jobs.load_resource", lambda kind, rid: by_id.get(rid))

    monkeypatch.setattr(settings, "project_root", tmp_path)
    monkeypatch.setattr(settings, "workspace_dir", tmp_path / "workspace")
    monkeypatch.setattr(settings, "patch_jobs_dir", env.jobs_dir)
    monkeypatch.setattr(settings, "mpq_output_dir", env.mpq_dir)
    monkeypatch.setattr(settings, "reports_dir", env.reports_dir)
    monkeypatch.setattr(settings, "acore_deploy_dir", tmp_path / "deploy")
    monkeypatch.setattr(settings, "dbc_retired_file", tmp_path / "none" / "dbc-retired.yaml")
    monkeypatch.setattr(settings, "wow_dbc_dir", env.dbc_dir)
    monkeypatch.setattr(settings, "sql_updates_link_dir", env.sql_mounts.parent)
    monkeypatch.setattr(settings, "sql_mounts_dir", env.sql_mounts)
    monkeypatch.setattr(_release, "ensure_sql_symlink", lambda: None)
    monkeypatch.setattr(_sql, "ensure_sql_symlink", lambda: None)
    monkeypatch.setattr(_prune, "get_client_state", _NoPublisherArchives)
    monkeypatch.setattr(_builder, "prune_old_builds", env.pruned_batches.append)
    monkeypatch.setattr(_release, "prune_old_builds", env.pruned_batches.append)

    def _fake_changelog(mpq_dir: Path, ctx: dict[str, Any]) -> str:
        (mpq_dir / "changelog.md").write_text("# changelog\n", encoding="utf-8")
        return "template"

    monkeypatch.setattr(changelog, "write_changelog", _fake_changelog)
    fake_mpq = _fake_build_mpq(env)
    monkeypatch.setattr(_release, "build_mpq", fake_mpq)
    monkeypatch.setattr(_builder, "build_mpq", fake_mpq)

    # 非阵容行乱序散落在源表里；104001 是阵容行但内容过期（验证 force 重写）
    _write_dbc(
        env.dbc_dir / "CreatureModelData.dbc",
        [
            {"ID": 104004},
            {"ID": 104003},
            {"ID": 4000},
            {"ID": 104001, "ModelName": "creature\\old\\alpha.m2"},
        ],
    )
    _write_dbc(env.dbc_dir / "CreatureDisplayInfo.dbc", [{"ID": 140003}])
    _write_dbc(env.dbc_dir / "Spell.dbc", [{"ID": 80003}, {"ID": 80001}])
    _write_dbc(env.dbc_dir / "Item.dbc", [{"ID": 91004}, {"ID": 91003}, {"ID": 91001}])
    for name in ("0000_debug_triage", "0001_oldslug", "0002_beta", "0003_gamma", "0009_orphan"):
        (env.sql_mounts / name).mkdir(parents=True)
        (env.sql_mounts / name / "old.sql").write_text("-- old\n", encoding="utf-8")
    return env


def test_release_dry_run_writes_plan_without_touching_anything(env: _Env) -> None:
    """dry-run 只落结构化计划：阵容、修剪、模块目录、SQL 比对，其余文件字节不变。"""
    before = _snapshot(env.root)

    result = mpb.build_mount_patches(mpb.BuildOptions(release=True, dry_run=True))

    assert result["mode"] == "production" and result["dry_run"] is True
    assert result["jobs"] == ["mount_0001", "mount_0002"]
    plan_path = Path(result["release_plan_path"])
    assert plan_path.parent == env.reports_dir
    assert plan_path.name.startswith("release-plan-")
    after = _snapshot(env.root)
    assert set(after) - set(before) == {str(plan_path.relative_to(env.root))}
    assert all(after[key] == data for key, data in before.items())
    assert not env.jobs_dir.exists() and not env.mpq_dir.exists()

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert plan["lineup"] == {"count": 2, "job_ids": ["mount_0001", "mount_0002"]}
    assert {item["job_id"] for item in plan["excluded"]} == {"mount_0003", "mount_0004"}
    prune = plan["dbc_prune"]
    assert prune["CreatureModelData.dbc"]["delete_ids"] == [104003, 104004]
    assert prune["CreatureDisplayInfo.dbc"]["delete_ids"] == [140003]
    assert prune["Spell.dbc"]["delete_ids"] == [80003]
    assert prune["Item.dbc"]["delete_ids"] == [91003, 91004]
    cleanup = plan["module_cleanup"]
    assert cleanup["action"] == "move" and cleanup["first_run"] is True
    assert cleanup["delete"] == {
        "no_yaml": ["0009_orphan"],
        "not_in_lineup": ["0003_gamma"],
        "stale_slug": ["0001_oldslug"],
    }
    assert cleanup["keep"] == ["0000_debug_triage", "0002_beta"]
    assert plan["sql"]["counts"] == {"new": 2}
    assert plan["obfuscation"] == "basic"
    assert env.mpq_calls == []


def test_release_preflight_blocks_on_lineup_shrink(env: _Env) -> None:
    """现役补丁含非阵容 job：默认中止（零写入），确认后才放行并记录收缩。"""
    stale = env.dist_dir / "20260101_000000"
    stale.mkdir(parents=True)
    (stale / "patch-zhCN-6.mpq").touch()
    (stale / "manifest.json").write_text(
        json.dumps({"jobs": ["mount_0001", "mount_0003"]}), encoding="utf-8"
    )

    with pytest.raises(mpb.ReleasePreflightError) as exc_info:
        mpb.build_mount_patches(mpb.BuildOptions(release=True, dry_run=True))
    assert exc_info.value.shrink == ["mount_0003"]
    assert "mount_0003" in str(exc_info.value)
    assert not env.reports_dir.exists()
    assert not env.jobs_dir.exists()

    result = mpb.build_mount_patches(
        mpb.BuildOptions(release=True, dry_run=True, accept_lineup_shrink=True)
    )
    plan = json.loads(Path(result["release_plan_path"]).read_text(encoding="utf-8"))
    assert plan["lineup_shrink"] == ["mount_0003"]


def test_release_rebuilds_release_area_from_lineup(env: _Env) -> None:
    """实跑后：DBC 只剩阵容行且升序、模块目录 == 阵容、MPQ 为 production
    且缺省 basic 混淆、SQL 落模块。"""
    result = mpb.build_mount_patches(mpb.BuildOptions(release=True))

    assert result["mode"] == "production" and result["dry_run"] is False
    assert result["obfuscation"] == "basic"
    assert result["jobs"] == ["mount_0001", "mount_0002"]
    assert env.pruned_batches == [Path(result["mpq_path"]).parent.name]

    # DBC：非阵容行剪掉、官方行保留、阵容行 force 重写、ID 升序
    assert _ids(env.dbc_dir / "CreatureModelData.dbc") == [4000, 104001, 104002]
    cmd = DBCFile(env.dbc_dir / "CreatureModelData.dbc")
    cmd.load()
    assert (
        cmd.get(ID=104001).to_dict()["ModelName"]
        == env.mounts[0].dbc.creature_model_data.model_name
    )
    assert _ids(env.dbc_dir / "CreatureDisplayInfo.dbc") == [140001, 140002]
    assert _ids(env.dbc_dir / "Spell.dbc") == [80001, 80002]
    assert _ids(env.dbc_dir / "Item.dbc") == [91001, 91002]

    # 模块目录：首跑移入备份，剩余目录 == 阵容
    assert sorted(p.name for p in env.sql_mounts.iterdir()) == [
        "0000_debug_triage",
        "0001_alpha",
        "0002_beta",
    ]
    backup_dirs = sorted(p.name for p in env.backups_dir.iterdir() if p.is_dir())
    assert len(backup_dirs) == 1 and backup_dirs[0].startswith("mcc-release-split-")
    backup_dir = env.backups_dir / backup_dirs[0]
    assert sorted(p.name for p in backup_dir.iterdir()) == [
        "0001_oldslug",
        "0003_gamma",
        "0009_orphan",
    ]
    assert (env.backups_dir / ".release-split-initialized").is_file()

    # SQL 落模块目录且字节稳定（头无 Date/Job）
    add_sql = env.sql_mounts / "0001_alpha" / "0001_mount_add.sql"
    assert add_sql.is_file()
    assert (env.sql_mounts / "0002_beta" / "0002_mount_add.sql").is_file()
    text = add_sql.read_text(encoding="utf-8")
    assert "-- Date:" not in text and "-- Job:" not in text
    assert not (env.jobs_dir / "mount_0001" / "sql").exists()

    # MPQ 以 production 打包；退役集合随 retired_auto 显式传给打包（并写进 manifest 供
    # publish 行保全校验），不设进程状态
    assert len(env.mpq_calls) == 1
    call = env.mpq_calls[0]
    assert call["mode"] == "production" and call["obfuscation"] == "basic"
    retired_auto = call["manifest_extra"]["retired_auto"]
    # 退役 = 本次删除 ∪ 源表本就没有的非阵容行（140004/80004/…），重跑发布不并回
    assert retired_auto == {
        "CreatureModelData.dbc": [104003, 104004],
        "CreatureDisplayInfo.dbc": [140003, 140004],
        "Spell.dbc": [80003, 80004],
        "Item.dbc": [91003, 91004],
    }
    assert call["manifest_extra"]["lineup_shrink"] == []
    assert set(env.retired_seen["CreatureModelData.dbc"]) >= {104003, 104004}
    # 名单文件未被改动：不传 auto 的调用看不到这些行
    assert 104003 not in RetiredRows.load().for_table("CreatureModelData.dbc")
    assert set(call["sql_files"]) == {add_sql, env.sql_mounts / "0002_beta" / "0002_mount_add.sql"}

    # 任务状态、报告与发布报告
    for job_id in ("mount_0001", "mount_0002"):
        job = json.loads((env.jobs_dir / job_id / "job.json").read_text(encoding="utf-8"))
        assert job["status"] == "generated"
        assert job["summary"] == "处理 2 个坐骑"
    batch_dir = Path(result["mpq_path"]).parent
    assert (batch_dir / "manifest.json").is_file()
    assert (batch_dir / "changelog.md").is_file()
    assert Path(result["report_path"]).is_file() and Path(result["audit_path"]).is_file()
    report = json.loads(Path(result["release_report_path"]).read_text(encoding="utf-8"))
    assert report["mode"] == "production" and report["batch"] == batch_dir.name
    assert report["lineup"] == {"count": 2, "job_ids": ["mount_0001", "mount_0002"]}
    assert report["dbc"]["pruned"] == {
        "CreatureModelData.dbc": 2,
        "CreatureDisplayInfo.dbc": 1,
        "Spell.dbc": 1,
        "Item.dbc": 2,
    }
    assert report["dbc"]["actions"] == {"added": 5, "edited": 3}
    assert report["module_cleanup"]["moved"] == ["0001_oldslug", "0003_gamma", "0009_orphan"]
    assert report["sql"]["counts"] == {"written": 2}
    assert (env.reports_dir / f"release-{batch_dir.name}.json").read_bytes() == Path(
        result["release_report_path"]
    ).read_bytes()


def test_release_conflict_aborts_before_touching_release_area(env: _Env) -> None:
    """阵容内两只坐骑声明同一 DBC ID：冲突即中止，DBC / 模块目录 / MPQ 零写入。"""
    dup = env.mounts[1]
    cmd = dup.dbc.creature_model_data.model_copy(update={"id": 104001})
    env.mounts[1] = dup.model_copy(
        update={"dbc": dup.dbc.model_copy(update={"creature_model_data": cmd})}
    )
    dbc_before = _snapshot(env.dbc_dir)
    sql_before = _snapshot(env.sql_mounts)

    with pytest.raises(mpb.DbcConflictError) as exc_info:
        mpb.build_mount_patches(mpb.BuildOptions(release=True, dry_run=True))
    assert exc_info.value.job_ids == ["mount_0002"]
    assert not env.reports_dir.exists()
    with pytest.raises(mpb.DbcConflictError):
        mpb.build_mount_patches(mpb.BuildOptions(release=True))
    assert _snapshot(env.dbc_dir) == dbc_before
    assert _snapshot(env.sql_mounts) == sql_before
    assert env.mpq_calls == []


def test_release_second_run_is_stable(env: _Env) -> None:
    """发布区已是阵容纯函数时再跑一次：零修剪、SQL 全 unchanged、模块目录不再变动。"""
    mpb.build_mount_patches(mpb.BuildOptions(release=True))
    result = mpb.build_mount_patches(mpb.BuildOptions(release=True))

    report = json.loads(Path(result["release_report_path"]).read_text(encoding="utf-8"))
    assert report["dbc"]["pruned"] == {}
    assert report["sql"]["counts"] == {"unchanged": 2}
    assert report["module_cleanup"] == {"removed": []}
    assert sorted(p.name for p in env.sql_mounts.iterdir()) == [
        "0000_debug_triage",
        "0001_alpha",
        "0002_beta",
    ]
    assert _ids(env.dbc_dir / "CreatureModelData.dbc") == [4000, 104001, 104002]


def test_debug_build_keeps_sql_in_job_dir_and_marks_staging(env: _Env) -> None:
    """调试构建：SQL 只写任务目录 sql/，批次 mode=staging，不碰模块目录与非阵容行。"""
    for mount in env.mounts[:2]:
        _write_job_json(env.jobs_dir / f"mount_{mount.id:04d}", mount)

    result = mpb.build_mount_patches(mpb.BuildOptions(job_ids=["mount_0001", "mount_0002"]))

    assert result["mode"] == "staging"
    assert result["obfuscation"] == "none"
    assert (env.jobs_dir / "mount_0001" / "sql" / "0001_mount_add.sql").is_file()
    assert (env.jobs_dir / "mount_0002" / "sql" / "0002_mount_add.sql").is_file()
    assert not (env.sql_mounts / "0001_alpha").exists()
    assert (env.sql_mounts / "0003_gamma" / "old.sql").is_file()
    assert env.mpq_calls[0]["mode"] == "staging" and env.mpq_calls[0]["manifest_extra"] is None
    assert env.mpq_calls[0]["obfuscation"] == "none"
    assert set(_ids(env.dbc_dir / "CreatureModelData.dbc")) == {
        4000,
        104001,
        104002,
        104003,
        104004,
    }
    assert (env.jobs_dir / "mount_0001" / "job.json").is_file()


def test_job_summary_uses_resource_type_label() -> None:
    """摘要文案按 job 的资源类型区分，宠物 job 不再写成坐骑。"""
    from types import SimpleNamespace

    mount = SimpleNamespace(resource=SimpleNamespace(resource_type="mount"))
    pet = SimpleNamespace(resource=SimpleNamespace(resource_type="pet"))
    assert _reports._contexts_summary([mount, mount]) == "处理 2 个坐骑"
    assert _reports._contexts_summary([pet]) == "处理 1 个小宠物"
    assert _reports._contexts_summary([mount, pet]) == "处理 2 个资源（坐骑 1、小宠物 1）"


def test_build_rejects_unknown_obfuscation_level(env: _Env) -> None:
    """混淆等级只认 none/basic——非法值不能静默当成不混淆放过去。"""
    with pytest.raises(mpb.MountPatchBuilderError, match="混淆等级"):
        mpb.build_mount_patches(mpb.BuildOptions(release=True, obfuscation="encrypted"))
