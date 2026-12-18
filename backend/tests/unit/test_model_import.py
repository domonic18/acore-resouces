"""模型导入编排与预检的单元测试。

用最小可解析的 M2/SKIN 字节构造模型目录，不依赖真实模型文件；
目录/SQLite 环境通过 monkeypatch 隔离，绝不写真实 sources/data。
"""

from __future__ import annotations

import struct
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.schemas.resource import AddedStatus, DebugStatus
from app.services import resource_store
from app.services.model_import import (
    ModelImportError,
    allocate_id,
    build_model_name,
    import_resource,
    pick_main_m2,
    resolve_source,
)
from app.services.model_import_check import run_prechecks


@pytest.fixture()
def import_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    sources = tmp_path / "sources"
    resources = tmp_path / "data" / "resources"
    (sources / "mounts").mkdir(parents=True)
    (resources / "mounts").mkdir(parents=True)
    monkeypatch.setattr(settings, "sources_dir", sources)
    monkeypatch.setattr(settings, "resources_dir", resources)
    monkeypatch.setattr(settings, "project_root", tmp_path)
    monkeypatch.setattr(settings, "registry_file", resources.parent / "registry.json")
    return SimpleNamespace(sources=sources, resources=resources)


def _write_m2_v264(
    path: Path,
    textures: list[str] | None = None,
    external_anims: list[int] | None = None,
) -> None:
    """写出最小可解析的 v264 M2；external_anims 列出外置 .anim（flags=0）的动画 ID。"""
    name = b"model\x00"
    tex_blobs = [tex.encode() + b"\x00" for tex in textures or []]
    tex_entries = b"".join(struct.pack("<IIII", 0, 0, len(blob), 0) for blob in tex_blobs)
    anim_records = b"".join(
        struct.pack("<HHIfI", anim_id, 0, 0, 0.0, 0) + b"\x00" * 48
        for anim_id in external_anims or []
    )

    pos = 0x100
    name_off = pos
    pos += len(name)
    tex_table_off = pos
    pos += len(tex_entries)
    anim_table_off = pos
    pos += len(anim_records)
    strings_off = pos
    filenames_blob = b""
    str_offsets: list[int] = []
    for blob in tex_blobs:
        str_offsets.append(strings_off + len(filenames_blob))
        filenames_blob += blob

    data = bytearray(strings_off + len(filenames_blob))
    data[0:4] = b"MD20"
    struct.pack_into("<I", data, 0x04, 264)
    struct.pack_into("<II", data, 0x08, len(name), name_off)
    struct.pack_into("<I", data, 0x1C, len(external_anims or []))
    struct.pack_into("<I", data, 0x20, anim_table_off if anim_records else 0)
    struct.pack_into("<II", data, 0x50, len(tex_blobs), tex_table_off if tex_blobs else 0)
    struct.pack_into("<II", data, 0x80, 0, 0)
    data[name_off : name_off + len(name)] = name
    for index, blob in enumerate(tex_blobs):
        entry = tex_table_off + index * 16
        data[entry : entry + 16] = struct.pack("<IIII", 0, 0, len(blob), str_offsets[index])
    data[anim_table_off : anim_table_off + len(anim_records)] = anim_records
    data[strings_off : strings_off + len(filenames_blob)] = filenames_blob
    path.write_bytes(bytes(data))


def _write_skin(path: Path) -> None:
    data = bytearray(0x40)
    data[0:4] = b"SKIN"
    struct.pack_into("<I", data, 28, 1)
    path.write_bytes(bytes(data))


def _make_model_dir(root: Path, *, textures: list[str] | None = None, skin: bool = True) -> Path:
    """标准包结构：外层文件夹 / 内层模型文件夹 / 模型文件。"""
    inner = root / "model"
    inner.mkdir(parents=True)
    _write_m2_v264(inner / "model.m2", textures=textures)
    if skin:
        _write_skin(inner / "model00.skin")
    for tex in textures or []:
        (inner / tex.rpartition("\\")[-1]).write_bytes(b"BLP")
    return root


# ---------- resolve_source ----------


def test_resolve_source_inplace(import_env: SimpleNamespace) -> None:
    source = _make_model_dir(import_env.sources / "mounts" / "FooBar测试")

    resolved = resolve_source(source, "mount", folder=None)

    assert resolved.kind == "inplace"
    assert resolved.model_dir == source


def test_resolve_source_copies_external_dir(import_env: SimpleNamespace) -> None:
    external = _make_model_dir(import_env.sources.parent / "staging" / "FooBar测试")

    resolved = resolve_source(external, "mount", folder="FooBar鱼人坐骑")

    assert resolved.kind == "copy"
    assert resolved.model_dir == import_env.sources / "mounts" / "FooBar鱼人坐骑"
    assert (resolved.model_dir / "model" / "model.m2").is_file()


def test_resolve_source_external_requires_folder(import_env: SimpleNamespace) -> None:
    external = _make_model_dir(import_env.sources.parent / "staging" / "FooBar")

    with pytest.raises(ModelImportError, match="--folder"):
        resolve_source(external, "mount", folder=None)


def test_resolve_source_extracts_zip_and_flattens_root(import_env: SimpleNamespace) -> None:
    staging = import_env.sources.parent / "staging"
    staging.mkdir(parents=True)
    with zipfile.ZipFile(staging / "pack.zip", "w") as zf:
        zf.writestr("pack-root/model/model.m2", b"stub")

    resolved = resolve_source(staging / "pack.zip", "mount", folder="Pack打包")

    assert resolved.kind == "zip"
    assert (resolved.model_dir / "model" / "model.m2").is_file()
    assert not (resolved.model_dir / "pack-root").exists()


def test_resolve_source_zip_requires_folder(import_env: SimpleNamespace) -> None:
    staging = import_env.sources.parent / "staging"
    staging.mkdir(parents=True)
    (staging / "pack.zip").write_bytes(b"stub")

    with pytest.raises(ModelImportError, match="--folder"):
        resolve_source(staging / "pack.zip", "mount", folder=None)


def test_resolve_source_rejects_rar(import_env: SimpleNamespace) -> None:
    staging = import_env.sources.parent / "staging"
    staging.mkdir(parents=True)
    (staging / "pack.rar").write_bytes(b"stub")

    with pytest.raises(ModelImportError, match="rar"):
        resolve_source(staging / "pack.rar", "mount", folder="X")


def test_resolve_source_refuses_existing_target(import_env: SimpleNamespace) -> None:
    external = _make_model_dir(import_env.sources.parent / "staging" / "FooBar")
    # 目标目录先建出来，外部目录复制应报错
    target = import_env.sources / "mounts" / "Target已占用"
    target.mkdir()
    with pytest.raises(ModelImportError, match="已存在"):
        resolve_source(external, "mount", folder="Target已占用")


# ---------- pick_main_m2 / build_model_name ----------


def test_pick_main_m2_single(import_env: SimpleNamespace) -> None:
    model_dir = _make_model_dir(import_env.sources / "mounts" / "Solo单模")

    assert pick_main_m2(model_dir, None).name == "model.m2"


def test_pick_main_m2_prefers_folder_stem(import_env: SimpleNamespace) -> None:
    model_dir = import_env.sources / "mounts" / "Raven乌鸦"
    model_dir.mkdir(parents=True)
    _write_m2_v264(model_dir / "unrelated.m2")
    _write_m2_v264(model_dir / "RavenMount.m2")

    assert pick_main_m2(model_dir, None).name == "RavenMount.m2"


def test_pick_main_m2_ambiguous_requires_hint(import_env: SimpleNamespace) -> None:
    model_dir = import_env.sources / "mounts" / "Camel骆驼"
    model_dir.mkdir(parents=True)
    _write_m2_v264(model_dir / "CamelMount.m2")
    _write_m2_v264(model_dir / "CamelMountWhite.m2")

    with pytest.raises(ModelImportError, match="--model-name"):
        pick_main_m2(model_dir, None)

    chosen = pick_main_m2(model_dir, "creature\\camel\\CamelMountWhite.m2")
    assert chosen.name == "CamelMountWhite.m2"


def test_build_model_name_keeps_disk_case() -> None:
    model_dir = Path("/tmp/x")
    m2 = model_dir / "SpectralTiger" / "SpectralTiger.m2"
    assert build_model_name(model_dir, m2) == "creature\\SpectralTiger\\SpectralTiger.m2"

    flat = model_dir / "flatmount.m2"
    assert build_model_name(model_dir, flat) == "creature\\flatmount\\flatmount.m2"


# ---------- allocate_id ----------


def _write_mount_yaml(resources: Path, resource_id: int, folder: str) -> None:
    (resources / "mounts" / f"{resource_id:04d}-{folder}.yaml").write_text(
        f"id: {resource_id}\nmodel_folder: {folder}\n", encoding="utf-8"
    )


def test_allocate_id_auto_max_plus_one(import_env: SimpleNamespace) -> None:
    _write_mount_yaml(import_env.resources, 2, "b")
    _write_mount_yaml(import_env.resources, 9, "i")

    assert allocate_id("mount", None) == 10


def test_allocate_id_explicit_with_duplicate_check(import_env: SimpleNamespace) -> None:
    _write_mount_yaml(import_env.resources, 5, "five")

    assert allocate_id("mount", 6) == 6
    with pytest.raises(ModelImportError, match="已被占用"):
        allocate_id("mount", 5)


# ---------- run_prechecks ----------


def test_prechecks_happy_path(import_env: SimpleNamespace) -> None:
    model_dir = _make_model_dir(
        import_env.sources / "mounts" / "Good健康", textures=["creature\\model\\tex.blp"]
    )
    m2 = model_dir / "model" / "model.m2"

    report = run_prechecks(model_dir, m2, "creature\\model\\model.m2")

    assert not report.has_errors
    assert report.issues == []
    assert report.found_textures == ["tex.blp"]


def test_prechecks_missing_skin_is_error(import_env: SimpleNamespace) -> None:
    model_dir = _make_model_dir(import_env.sources / "mounts" / "NoSkin", skin=False)

    report = run_prechecks(model_dir, model_dir / "model" / "model.m2", "creature\\model\\model.m2")

    assert report.has_errors
    assert any("skin" in issue.message for issue in report.issues)


def test_prechecks_missing_texture_is_warning(import_env: SimpleNamespace) -> None:
    model_dir = _make_model_dir(
        import_env.sources / "mounts" / "NoTex", textures=["creature\\model\\gone.blp"]
    )
    (model_dir / "model" / "gone.blp").unlink()  # 只引用、不给文件

    report = run_prechecks(model_dir, model_dir / "model" / "model.m2", "creature\\model\\model.m2")

    assert not report.has_errors
    assert any(issue.level == "warning" and "gone.blp" in issue.message for issue in report.issues)


def test_prechecks_missing_external_anim_is_error(import_env: SimpleNamespace) -> None:
    model_dir = import_env.sources / "mounts" / "ExtAnim"
    inner = model_dir / "model"
    inner.mkdir(parents=True)
    _write_m2_v264(inner / "model.m2", external_anims=[530])
    _write_skin(inner / "model00.skin")

    report = run_prechecks(model_dir, inner / "model.m2", "creature\\model\\model.m2")

    assert report.has_errors
    assert any("model0530-00.anim" in issue.message for issue in report.issues)


def test_prechecks_uppercase_extension_warning(import_env: SimpleNamespace) -> None:
    model_dir = _make_model_dir(import_env.sources / "mounts" / "Upper大写")
    (model_dir / "model" / "ICON.BLP").write_bytes(b"BLP")

    report = run_prechecks(model_dir, model_dir / "model" / "model.m2", "creature\\model\\model.m2")

    assert not report.has_errors
    assert any("大写扩展名" in issue.message for issue in report.issues)


# ---------- import_resource 整体编排 ----------


def test_import_resource_builds_minimal_draft(import_env: SimpleNamespace) -> None:
    model_dir = _make_model_dir(
        import_env.sources / "mounts" / "Draft草稿", textures=["creature\\model\\tex.blp"]
    )
    _write_mount_yaml(import_env.resources, 1, "existing")
    (model_dir / "model" / "ICON.BLP").write_bytes(b"BLP")  # 注入大写扩展警告

    result = import_resource(model_dir, "mount")

    assert result.resource is not None
    draft = result.resource
    assert draft.id == 2
    assert draft.model_folder == "Draft草稿"
    assert draft.debug_status is DebugStatus.PENDING
    assert draft.added_status is AddedStatus.NOT_ADDED
    assert draft.star_rating is None
    assert draft.official_db.name is None
    assert draft.dbc.creature_model_data.model_name == "creature\\model\\model.m2"
    notes = draft.notes or ""
    assert "在位目录" in notes
    assert "预检报告" in notes
    assert "大写扩展名" in notes
    assert "tex.blp" in notes  # 贴图变体候选只进 notes
    assert any(issue.level == "warning" for issue in result.report.issues)


def test_import_resource_blocked_by_errors(import_env: SimpleNamespace) -> None:
    model_dir = _make_model_dir(import_env.sources / "mounts" / "Broken残包", skin=False)

    result = import_resource(model_dir, "mount")

    assert result.resource is None
    assert result.report.has_errors


def test_import_resource_execute_saves_yaml(
    import_env: SimpleNamespace,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_engine = create_engine(f"sqlite:///{tmp_path / 'cache.db'}")
    monkeypatch.setattr(resource_store, "engine", test_engine)
    monkeypatch.setattr(resource_store, "SessionLocal", sessionmaker(bind=test_engine))
    model_dir = _make_model_dir(import_env.sources / "mounts" / "Saved已存")

    result = import_resource(model_dir, "mount", execute=True)

    assert result.resource is not None
    yaml_files = list((import_env.resources / "mounts").glob("0001-*.yaml"))
    assert len(yaml_files) == 1
    assert resource_store.list_resources("mount")[0].model_folder == "Saved已存"
