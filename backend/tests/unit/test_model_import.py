"""模型导入编排与预检的单元测试。

用最小可解析的 M2/SKIN 字节构造模型目录，不依赖真实模型文件；
目录/SQLite 环境通过 monkeypatch 隔离，绝不写真实 sources/data。
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.resources.import_check import run_prechecks
from app.resources.importer import (
    ModelImportError,
    allocate_id,
    build_model_name,
    import_resource,
    pick_main_m2,
    resolve_source,
)
from app.schemas.resource import AddedStatus, DebugStatus
from tests.factories import make_anim_record, make_mount, write_m2, write_resource, write_skin


@pytest.fixture()
def import_env(resource_workspace: dict[str, Path]) -> SimpleNamespace:
    """资源真相源与 SQLite 缓存一并隔离（草稿落盘会同步缓存）。"""
    (resource_workspace["sources"] / "mounts").mkdir(parents=True)
    (resource_workspace["resources"] / "mounts").mkdir(parents=True)
    return SimpleNamespace(
        sources=resource_workspace["sources"], resources=resource_workspace["resources"]
    )


def _write_m2_v264(
    path: Path,
    textures: list[str] | None = None,
    external_anims: list[int] | None = None,
) -> None:
    """本场景模型：贴图全为 type 0，``external_anims`` 列出外置 .anim 的动画 ID。"""
    write_m2(
        path,
        textures=[(0, tex) for tex in textures or []],
        animations=[make_anim_record(anim_id) for anim_id in external_anims or []],
    )


def _make_model_dir(root: Path, *, textures: list[str] | None = None, skin: bool = True) -> Path:
    """标准包结构：外层文件夹 / 内层模型文件夹 / 模型文件。"""
    inner = root / "model"
    inner.mkdir(parents=True)
    _write_m2_v264(inner / "model.m2", textures=textures)
    if skin:
        write_skin(inner / "model00.skin")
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


def test_allocate_id_auto_max_plus_one(import_env: SimpleNamespace) -> None:
    write_resource(import_env.resources, make_mount(2, model_folder="b"))
    write_resource(import_env.resources, make_mount(9, model_folder="i"))

    assert allocate_id("mount", None) == 10


def test_allocate_id_explicit_with_duplicate_check(import_env: SimpleNamespace) -> None:
    write_resource(import_env.resources, make_mount(5, model_folder="five"))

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
    write_skin(inner / "model00.skin")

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
    write_resource(import_env.resources, make_mount(1, model_folder="existing"))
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
