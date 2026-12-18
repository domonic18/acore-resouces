"""发布阵容推导、dist 差集与坐骑分层状态测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.config import settings
from app.schemas.resource import AddedStatus, DebugStatus, Mount, Pet
from app.services import patch_lineup
from app.services.patch_db_applier import DbApplyError


def _mount(
    mount_id: int,
    debug: DebugStatus = DebugStatus.PASSED,
    added: AddedStatus = AddedStatus.TESTING,
    item_entry: int = 90001,
) -> Mount:
    return Mount(
        id=mount_id,
        model_folder=f"m{mount_id}",
        debug_status=debug,
        added_status=added,
        official_db={"name": f"坐骑{mount_id}"},
        db={"item_template": {"entry": item_entry}},
    )


def _write_batch(
    root: Path, batch_id: str, jobs: list[str], *, mpq: bool = True, mode: str | None = None
) -> Path:
    batch = root / batch_id
    batch.mkdir(parents=True)
    if mpq:
        (batch / "patch-zhCN-6.mpq").write_bytes(b"mpq")
    manifest: dict[str, object] = {"batch": batch_id, "jobs": jobs}
    if mode is not None:
        manifest["mode"] = mode
    (batch / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return batch


def test_derive_lineup_splits_by_gate_and_explains() -> None:
    lineup = patch_lineup.derive_lineup(
        [
            _mount(1),
            _mount(2, added=AddedStatus.OFFICIAL),
            _mount(3, added=AddedStatus.NOT_ADDED),
            _mount(4, debug=DebugStatus.PENDING, added=AddedStatus.NOT_ADDED),
            _mount(5, debug=DebugStatus.FAILED, added=AddedStatus.NOT_ADDED),
            _mount(6, debug=DebugStatus.PENDING, added=AddedStatus.TESTING),
        ]
    )
    assert sorted(r.id for r in lineup.resources) == [1, 2]
    assert lineup.job_ids == frozenset({"mount_0001", "mount_0002"})
    reasons = {e.resource_id: e.reason for e in lineup.excluded}
    assert reasons[3] == "调试通过但未添加（added_status=not_added）"
    assert reasons[4] == "待调试 / 未添加"
    assert reasons[6] == "待调试 / 测试添加"
    assert {e.stage for e in lineup.excluded} == {"retired", "candidate", "eliminated", "testing"}


def test_derive_lineup_accepts_any_resource_type() -> None:
    """阵容门在 ResourceBase 上：非坐骑资源按同样的门进出阵容，job id 带类型前缀。"""
    pet = Pet(
        id=9,
        model_folder="p9",
        debug_status=DebugStatus.PASSED,
        added_status=AddedStatus.TESTING,
        official_db={"name": "小宠物9"},
    )
    pending = Pet(id=10, model_folder="p10", official_db={"name": "小宠物10"})
    snapshot = patch_lineup.derive_lineup([pet, pending])
    assert snapshot.job_ids == frozenset({"pet_0009"})
    assert [r.id for r in snapshot.resources] == [9]
    assert [e.job_id for e in snapshot.excluded] == ["pet_0010"]


def test_dist_jobs_only_count_published_batches(tmp_path: Path) -> None:
    _write_batch(tmp_path, "20260101_000001", ["mount_0001", "mount_0002"])
    _write_batch(tmp_path, "20260101_000002", ["mount_0003"], mpq=False)
    _write_batch(tmp_path, "20260101_000003", [], mpq=True)
    (tmp_path / "20260101_000003" / "manifest.json").unlink()
    assert patch_lineup.current_dist_jobs(tmp_path) == frozenset({"mount_0001", "mount_0002"})
    assert patch_lineup.current_dist_jobs(tmp_path / "missing") == frozenset()


def test_shrink_is_dist_minus_lineup(tmp_path: Path) -> None:
    _write_batch(tmp_path, "20260101_000001", ["mount_0001", "mount_0385", "mount_0013"])
    assert patch_lineup.compute_lineup_shrink({"mount_0001"}, tmp_path) == [
        "mount_0013",
        "mount_0385",
    ]
    assert (
        patch_lineup.compute_lineup_shrink({"mount_0001", "mount_0385", "mount_0013"}, tmp_path)
        == []
    )


def test_batch_mode_reads_manifest_and_defaults_none(tmp_path: Path) -> None:
    prod = _write_batch(tmp_path, "20260101_000001", [], mode="production")
    legacy = _write_batch(tmp_path, "20260101_000002", [])
    assert patch_lineup.batch_mode(prod) == "production"
    assert patch_lineup.batch_mode(legacy) is None
    assert patch_lineup.batch_mode(tmp_path / "missing") is None


def test_collect_mount_status_layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import resource_store

    monkeypatch.setattr(resource_store, "load_resource", lambda _t, _i: _mount(7, item_entry=90007))
    monkeypatch.setattr(settings, "patch_jobs_dir", tmp_path / "jobs")
    monkeypatch.setattr(settings, "workspace_dir", tmp_path)
    monkeypatch.setattr(settings, "mpq_output_dir", tmp_path / "mpq")
    job_dir = tmp_path / "jobs" / "mount_0007"
    job_dir.mkdir(parents=True)
    (job_dir / "job.json").write_text(json.dumps({"job_id": "mount_0007", "status": "generated"}))
    _write_batch(tmp_path / "mpq", "20260101_000001", ["mount_0007"], mode="staging")
    _write_batch(tmp_path / "dist", "20260101_000002", ["mount_0007"], mode="production")
    monkeypatch.setattr(
        patch_lineup, "_dbc_row_state", lambda _m: {"Item.dbc": {"worktree": True, "head": False}}
    )

    from app.services import patch_db_applier

    monkeypatch.setattr(patch_db_applier, "run_mysql", lambda _sql: "1\n")
    status = patch_lineup.collect_mount_status(7)
    assert status["in_lineup"] is True
    assert status["stage"] == "testing"
    assert status["job"] == {"status": "generated"}
    assert status["staging_batches"] == [{"batch_id": "20260101_000001", "mode": "staging"}]
    assert status["production_batches"] == [{"batch_id": "20260101_000002", "mode": "production"}]
    assert status["in_production_batch"] is True
    assert status["test_db"] == {"imported": True, "error": None}
    assert status["dbc_rows"]["Item.dbc"]["worktree"] is True

    def _boom(_sql: str) -> str:
        raise DbApplyError("docker 不可用")

    monkeypatch.setattr(patch_db_applier, "run_mysql", _boom)
    assert patch_lineup.collect_mount_status(7)["test_db"] == {
        "imported": None,
        "error": "docker 不可用",
    }


def test_collect_mount_status_rejects_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import resource_store

    monkeypatch.setattr(resource_store, "load_resource", lambda _t, _i: None)
    with pytest.raises(LookupError):
        patch_lineup.collect_mount_status(9999)


def test_head_record_ids_keeps_table_name_for_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    """HEAD blob 落临时文件再解析：DBCFile 按文件名查 schema 注册表，临时文件必须保留表名。"""
    import struct
    import subprocess
    import tempfile
    import warnings

    from wow_dbc_tool import DBCFile
    from wow_dbc_tool.schema.field_def import FieldDef

    schema = [
        FieldDef("ID", "uint32", 0),
        FieldDef("Flags", "uint32", 4),
        FieldDef("ModelName", "string", 8),
    ]
    with tempfile.TemporaryDirectory() as tmp_dir:
        path = Path(tmp_dir) / "CreatureModelData.dbc"
        path.write_bytes(
            struct.pack("<4sIIII", b"WDBC", 0, len(schema), 4 * len(schema), 1) + b"\x00"
        )
        dbc = DBCFile(path, schema=schema)
        dbc.load()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            dbc.add(ID=104001, ModelName="creature\\x.m2")
        dbc.save(path)
        blob = path.read_bytes()

    monkeypatch.setattr(
        patch_lineup.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess([], 0, blob, "")
    )
    ids = patch_lineup._head_record_ids(Path("/repo"), Path("src/dbc/CreatureModelData.dbc"))
    assert ids == {104001}

    monkeypatch.setattr(
        patch_lineup.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess([], 128, b"", "fatal: bad revision"),
    )
    assert patch_lineup._head_record_ids(Path("/repo"), Path("src/dbc/Item.dbc")) is None
