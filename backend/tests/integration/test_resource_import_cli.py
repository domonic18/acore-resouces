"""resource import CLI 集成测试：目录隔离 + SQLite 隔离的全流程。"""

from __future__ import annotations

import struct
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from typer.testing import CliRunner

from app.cli.resource import app
from app.core.config import settings
from app.services import resource_store

runner = CliRunner()


@pytest.fixture()
def import_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    sources = tmp_path / "sources"
    resources = tmp_path / "data" / "resources"
    (sources / "mounts").mkdir(parents=True)
    (resources / "mounts").mkdir(parents=True)
    monkeypatch.setattr(settings, "sources_dir", sources)
    monkeypatch.setattr(settings, "resources_dir", resources)
    monkeypatch.setattr(settings, "project_root", tmp_path)
    monkeypatch.setattr(settings, "registry_file", resources.parent / "registry.json")
    # save_resource 会同步 SQLite；不隔离会把测试数据写进真实缓存库
    test_engine = create_engine(f"sqlite:///{tmp_path / 'cache.db'}")
    monkeypatch.setattr(resource_store, "engine", test_engine)
    monkeypatch.setattr(resource_store, "SessionLocal", sessionmaker(bind=test_engine))
    return sources


def _m2_bytes() -> bytes:
    data = bytearray(0x110)
    data[0:4] = b"MD20"
    struct.pack_into("<I", data, 0x04, 264)
    struct.pack_into("<II", data, 0x08, 6, 0x100)
    data[0x100:0x106] = b"model\x00"
    return bytes(data)


def _skin_bytes() -> bytes:
    data = bytearray(0x40)
    data[0:4] = b"SKIN"
    struct.pack_into("<I", data, 28, 1)
    return bytes(data)


def _make_model_dir(root: Path, filenames: list[str]) -> Path:
    inner = root / "model"
    inner.mkdir(parents=True)
    for name in filenames:
        path = inner / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = bytearray(0x100)
        if path.suffix == ".m2":
            path.write_bytes(_m2_bytes())
        elif path.suffix == ".skin":
            path.write_bytes(_skin_bytes())
        else:
            path.write_bytes(bytes(data))
    return root


def test_import_inplace_full_flow(import_env: Path) -> None:
    _make_model_dir(import_env / "mounts" / "Flow鱼人", ["model.m2", "model00.skin", "tex.blp"])

    result = runner.invoke(
        app, ["import", str(import_env / "mounts" / "Flow鱼人"), "mount", "--yes"]
    )

    assert result.exit_code == 0, result.output
    assert "导入预检报告" in result.output
    assert "已生成登记草稿" in result.output
    yaml_files = list((settings.resources_dir / "mounts").glob("0001-*.yaml"))
    assert len(yaml_files) == 1
    saved = resource_store.list_resources("mount")[0]
    assert saved.model_folder == "Flow鱼人"
    assert saved.debug_status.value == "pending"
    assert saved.added_status.value == "not_added"
    assert "预检报告" in (saved.notes or "")


def test_import_confirm_declined_writes_nothing(import_env: Path) -> None:
    _make_model_dir(import_env / "mounts" / "Declined拒绝", ["model.m2", "model00.skin"])

    result = runner.invoke(
        app, ["import", str(import_env / "mounts" / "Declined拒绝"), "mount"], input="n\n"
    )

    assert result.exit_code != 0
    assert "Aborted" in result.output
    assert list((settings.resources_dir / "mounts").glob("*.yaml")) == []


def test_import_errors_block_draft(import_env: Path) -> None:
    _make_model_dir(import_env / "mounts" / "Broken残包", ["model.m2"])  # 缺 .skin

    result = runner.invoke(
        app, ["import", str(import_env / "mounts" / "Broken残包"), "mount", "--yes"]
    )

    assert result.exit_code == 1
    assert "error" in result.output
    assert list((settings.resources_dir / "mounts").glob("*.yaml")) == []


def test_import_multi_m2_with_model_name_and_id(import_env: Path) -> None:
    _make_model_dir(
        import_env / "mounts" / "Camel骆驼",
        ["CamelMount.m2", "CamelMountWhite.m2", "CamelMount00.skin", "CamelMountWhite00.skin"],
    )

    result = runner.invoke(
        app,
        [
            "import",
            str(import_env / "mounts" / "Camel骆驼"),
            "mount",
            "--model-name",
            "creature\\Camel\\CamelMountWhite.m2",
            "--id",
            "42",
            "--yes",
        ],
    )

    assert result.exit_code == 0, result.output
    saved = resource_store.list_resources("mount")[0]
    assert saved.id == 42
    assert saved.dbc.creature_model_data.model_name == "creature\\model\\CamelMountWhite.m2"
    assert "个 .m2" in (saved.notes or "")


def test_import_zip_with_folder(import_env: Path) -> None:
    staging = import_env.parent / "staging"
    staging.mkdir()
    with zipfile.ZipFile(staging / "pack.zip", "w") as zf:
        zf.writestr("root/model/model.m2", _m2_bytes())
        zf.writestr("root/model/model00.skin", _skin_bytes())

    result = runner.invoke(
        app, ["import", str(staging / "pack.zip"), "mount", "--folder", "Zipped打包", "--yes"]
    )

    assert result.exit_code == 0, result.output
    assert (import_env / "mounts" / "Zipped打包" / "model" / "model.m2").is_file()
    assert resource_store.list_resources("mount")[0].model_folder == "Zipped打包"
