"""坐骑资源闭包审计单元测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.audit import mount as mount_audit
from app.audit import mount_assets
from app.audit.issues import SEVERITY_WARNING
from app.schemas.resource import Mount
from tests.factories import make_mount, write_m2, write_skin


def _make_mount(
    model_folder: str,
    model_name: str,
    texture_variation_1: str | None = None,
    resource_id: int = 1,
) -> Mount:
    """构造一个用于测试的坐骑资源。"""
    return make_mount(
        resource_id,
        model_folder=model_folder,
        dbc={
            "creature_model_data": {"id": 104000 + resource_id, "model_name": model_name},
            "creature_display_info": {
                "id": 140000 + resource_id,
                "model_id": 104000 + resource_id,
                "texture_variation_1": texture_variation_1,
            },
        },
    )


@pytest.fixture()
def model_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """准备一个假的坐骑资源目录，并把 resolve_resource_dir 指向它。"""
    sources = tmp_path / "sources" / "mounts"
    sources.mkdir(parents=True)
    monkeypatch.setattr(
        mount_assets, "resolve_resource_dir", lambda resource_type, folder: sources / folder
    )
    return sources


class _EmptyLookup:
    """始终返回「查不到记录」的 DBC 查询桩，避免单元测试依赖真实 DBC 文件。"""

    def get(self, dbc_file: str, record_id: int | None) -> dict[str, object] | None:
        return None


def _audit(mount: Mount) -> mount_audit.MountAuditResult:
    """审计单个坐骑（DBC 查询始终返回空）。"""
    return mount_audit.audit_mount(mount, _EmptyLookup())


def test_missing_source_dir_is_error(model_dir: Path) -> None:
    result = _audit(_make_mount("nope", "creature\\nope\\nope.m2"))
    assert [issue.code for issue in result.errors] == ["source_dir_missing"]


def test_missing_model_file_is_error(model_dir: Path) -> None:
    folder = model_dir / "demo"
    folder.mkdir()
    result = _audit(_make_mount("demo", "creature\\demo\\demo.m2"))
    assert [issue.code for issue in result.errors] == ["model_file_missing"]


def test_empty_type0_texture_used_by_geometry_is_error(model_dir: Path) -> None:
    folder = model_dir / "demo"
    folder.mkdir()
    write_m2(folder / "demo.m2", [(0, "")])
    write_skin(folder / "demo.skin", [0])

    result = _audit(_make_mount("demo", "creature\\demo\\demo.m2"))
    assert "texture_name_empty" in {issue.code for issue in result.errors}


def test_unused_empty_type0_texture_is_warning(model_dir: Path) -> None:
    folder = model_dir / "demo"
    folder.mkdir()
    write_m2(folder / "demo.m2", [(0, ""), (0, "demo.blp")])
    write_skin(folder / "demo.skin", [1])

    result = _audit(_make_mount("demo", "creature\\demo\\demo.m2"))
    empty = [issue for issue in result.issues if issue.code == "texture_name_empty"]
    assert len(empty) == 1
    assert empty[0].severity == SEVERITY_WARNING


def test_missing_texture_file_is_error(model_dir: Path) -> None:
    folder = model_dir / "demo"
    folder.mkdir()
    write_m2(folder / "demo.m2", [(0, "missing.blp")])
    write_skin(folder / "demo.skin", [0])

    result = _audit(_make_mount("demo", "creature\\demo\\demo.m2"))
    assert "texture_file_missing" in {issue.code for issue in result.errors}


def test_texture_lookup_is_case_insensitive(model_dir: Path) -> None:
    folder = model_dir / "demo"
    folder.mkdir()
    (folder / "camelmount_white.blp").write_bytes(b"BLP2")
    write_m2(folder / "demo.m2", [(0, "CAMELMOUNT_WHITE.blp")])
    write_skin(folder / "demo.skin", [0])

    result = _audit(_make_mount("demo", "creature\\demo\\demo.m2"))
    assert not [issue for issue in result.issues if issue.code == "texture_file_missing"]


def test_texture_variation_missing_blp_is_error(model_dir: Path) -> None:
    folder = model_dir / "demo"
    folder.mkdir()
    write_m2(folder / "demo.m2", [(11, "")])
    write_skin(folder / "demo.skin", [0])

    result = _audit(_make_mount("demo", "creature\\demo\\demo.m2", texture_variation_1="NOT_THERE"))
    assert "texture_variation_missing" in {issue.code for issue in result.errors}


def test_texture_variation_present_blp_passes(model_dir: Path) -> None:
    folder = model_dir / "demo"
    folder.mkdir()
    (folder / "camelmount_white.blp").write_bytes(b"BLP2")
    write_m2(folder / "demo.m2", [(11, "")])
    write_skin(folder / "demo.skin", [0])

    result = _audit(
        _make_mount("demo", "creature\\demo\\demo.m2", texture_variation_1="CAMELMOUNT_WHITE")
    )
    assert not [issue for issue in result.issues if issue.code.startswith("texture_variation")]


def test_same_model_with_different_variations_is_not_conflict(model_dir: Path) -> None:
    folder = model_dir / "demo"
    folder.mkdir()
    write_m2(folder / "demo.m2", [(11, "")])
    write_skin(folder / "demo.skin", [0])

    mounts = [
        _make_mount("demo", "creature\\demo\\demo.m2", "CAMELMOUNT_WHITE", resource_id=1),
        _make_mount("demo2", "creature\\demo\\demo.m2", "CAMELMOUNT_BROWN", resource_id=2),
    ]
    report = mount_audit.audit_mounts(mounts)
    assert not [issue for issue in report.results[0].issues if issue.code == "model_name_duplicate"]


def test_same_model_with_same_variations_is_conflict(model_dir: Path) -> None:
    folder = model_dir / "demo"
    folder.mkdir()
    write_m2(folder / "demo.m2", [(11, "")])
    write_skin(folder / "demo.skin", [0])

    mounts = [
        _make_mount("demo", "creature\\demo\\demo.m2", "CAMELMOUNT_WHITE", resource_id=1),
        _make_mount("demo2", "creature\\demo\\demo.m2", "CAMELMOUNT_WHITE", resource_id=2),
    ]
    report = mount_audit.audit_mounts(mounts)
    assert all(
        any(issue.code == "model_name_duplicate" for issue in result.issues)
        for result in report.results
    )


def test_report_to_dict_shape(model_dir: Path) -> None:
    result = _audit(_make_mount("nope", "creature\\nope\\nope.m2"))
    report = mount_audit.MountAuditReport(results=[result])
    payload = mount_audit.audit_report_to_dict(report)
    assert payload["summary"]["mounts"] == 1
    assert payload["summary"]["errors"] == 1
    codes = {issue["code"] for issue in payload["results"][0]["issues"]}
    assert "source_dir_missing" in codes
