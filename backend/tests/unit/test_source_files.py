"""sources 目录删除 / 重命名服务（app.resources.source_files）单元测试。

核心契约：目标类型规则（顶层 / 图标库 / 原生 display 目录 / 资源目录内外）；目录改名同步
改写 model_folder 并退役旧 YAML；M2 与关联文件只许改大小写；贴图词干改名须命中替换槽且
未被同目录 M2 内嵌引用；删除移入 workspace/trash、被引用时须确认；YAML 改写失败只记录
不回滚磁盘改名。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from app.resources import source_files
from app.resources.source_file_errors import (
    SourceFileConflictError,
    SourceFileForbiddenError,
    SourceFileNameInvalidError,
    SourceFileNotFoundError,
)
from app.resources.source_files import delete, inspect, rename
from app.resources.store import load_resource
from app.schemas.resource import Mount
from tests.factories import make_costume, make_mount, write_m2, write_resource, write_skin


class _FixedClock:
    """固定时间戳的 datetime 替身，让回收站目录名可控。"""

    @staticmethod
    def now() -> datetime:
        return datetime(2026, 12, 22, 12, 0, 0)


def _mount_dir(sources: Path, name: str = "deer") -> Path:
    """在临时 sources 下建一个坐骑模型目录。"""
    target = sources / "mounts" / name
    target.mkdir(parents=True)
    return target


def _deer_mount(mount_id: int, *, model_folder: str = "deer") -> Mount:
    """指向 mounts/{model_folder} 的坐骑：model_name=creature\\Deer.m2、替换槽 1=Deer。"""
    return make_mount(
        mount_id,
        model_folder=model_folder,
        official_db={"name": f"鹿{mount_id}"},
        dbc={
            "creature_model_data": {"id": 104000 + mount_id, "model_name": "creature\\Deer.m2"},
            "creature_display_info": {"id": 160000 + mount_id, "texture_variation_1": "Deer"},
        },
    )


def _yaml_names(resources: Path, resource_id: int) -> list[str]:
    return sorted(p.name for p in (resources / "mounts").glob(f"{resource_id:04d}-*.yaml"))


# -- inspect：引用清单与规则 --------------------------------------------------------


def test_inspect_lists_folder_model_and_texture_references(
    resource_workspace: dict[str, Path],
) -> None:
    _mount_dir(resource_workspace["sources"])
    write_resource(resource_workspace["resources"], _deer_mount(1))

    impact = inspect("mounts/deer")

    assert (impact.path, impact.name, impact.type) == ("mounts/deer", "deer", "directory")
    assert impact.rename_allowed and impact.delete_allowed
    assert {(ref.kind, ref.field) for ref in impact.references} == {
        ("model_folder", "model_folder"),
        ("model_name", "model_name"),
        ("texture_variation", "texture_variation_1"),
    }
    assert all(ref.resource_id == 1 and ref.resource_type == "mount" for ref in impact.references)
    dumped = {key for ref in impact.references for key in ref.model_dump()}
    assert dumped == {"resource_type", "resource_id", "resource_name", "kind", "field"}


def test_inspect_blocks_top_level_and_icon_library(resource_workspace: dict[str, Path]) -> None:
    sources = resource_workspace["sources"]
    (sources / "mounts").mkdir()
    icon = sources / "icons" / "interface" / "icons" / "inv_deer.blp"
    icon.parent.mkdir(parents=True)
    icon.write_bytes(b"BLP1")
    write_resource(
        resource_workspace["resources"],
        make_mount(1, model_folder="deer", official_db={"icon_name": "inv_deer"}),
    )

    for rel in ("mounts", "icons", "icons/interface"):
        blocked = inspect(rel)
        assert not blocked.rename_allowed and not blocked.delete_allowed, rel
        assert blocked.rename_block_reason and blocked.delete_block_reason

    icon_impact = inspect("icons/interface/icons/inv_deer.blp")
    (ref,) = icon_impact.references
    assert (ref.kind, ref.field, ref.resource_id) == ("icon", "icon_name", 1)
    assert not icon_impact.rename_allowed and not icon_impact.delete_allowed


def test_native_display_folder_blocks_rename_but_allows_delete(
    resource_workspace: dict[str, Path],
) -> None:
    (resource_workspace["sources"] / "costumes" / "native-16174").mkdir(parents=True)
    write_resource(resource_workspace["resources"], make_costume(5))

    impact = inspect("costumes/native-16174")

    assert not impact.rename_allowed and impact.delete_allowed
    assert impact.rename_block_reason and "display" in impact.rename_block_reason
    (ref,) = impact.references
    assert (ref.kind, ref.field, ref.resource_id) == ("model_folder", "costume.display_id", 5)
    with pytest.raises(SourceFileConflictError) as excinfo:
        rename("costumes/native-16174", "tiger")
    assert excinfo.value.reason == "blocked"


def test_dirs_inside_resource_dir_blocked_but_loose_groups_allowed(
    resource_workspace: dict[str, Path],
) -> None:
    sources = resource_workspace["sources"]
    (sources / "mounts" / "deer" / "sub").mkdir(parents=True)
    (sources / "mounts" / "AllianceLionMount" / "extra").mkdir(parents=True)
    write_resource(resource_workspace["resources"], _deer_mount(1))

    inner = inspect("mounts/deer/sub")
    assert not inner.rename_allowed and not inner.delete_allowed
    assert inner.rename_block_reason and "内部" in inner.rename_block_reason

    loose = inspect("mounts/AllianceLionMount/extra")
    assert loose.rename_allowed and loose.delete_allowed


# -- 路径解析 / 名称校验 ------------------------------------------------------------


def test_resolve_rejects_escape_missing_and_symlink(resource_workspace: dict[str, Path]) -> None:
    sources = resource_workspace["sources"]
    deer = _mount_dir(sources)
    (deer / "Deer.m2").write_bytes(b"")
    (sources / "mounts" / "link").symlink_to(deer)
    (deer / "link.blp").symlink_to(deer / "Deer.m2")

    for bad in ("", ".", "../x", "mounts/../mounts/deer", "/mounts/deer"):
        with pytest.raises(SourceFileForbiddenError):
            inspect(bad)
    for bad in ("mounts/nope", "mounts/deer/ghost.m2"):
        with pytest.raises(SourceFileNotFoundError):
            inspect(bad)
    for bad in ("mounts/link", "mounts/deer/link.blp"):
        with pytest.raises(SourceFileForbiddenError):
            inspect(bad)


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        " lead",
        "trail ",
        "a/b",
        "a\\b",
        "a:b",
        "a*b",
        "a?b",
        'a"b',
        "a<b",
        "a>b",
        "a|b",
        "a\x01b",
        ".",
        "..",
        "end.",
        "CON",
        "con.txt",
        "com1",
        "LPT9",
        "x" * 256,
        "鹿" * 86,
    ],
)
def test_rename_rejects_invalid_names(resource_workspace: dict[str, Path], bad_name: str) -> None:
    _mount_dir(resource_workspace["sources"])

    with pytest.raises(SourceFileNameInvalidError):
        rename("mounts/deer", bad_name)


# -- rename：目录 ------------------------------------------------------------------


def test_rename_shared_folder_updates_every_referencing_yaml(
    resource_workspace: dict[str, Path],
) -> None:
    _mount_dir(resource_workspace["sources"])
    resources = resource_workspace["resources"]
    write_resource(resources, _deer_mount(1))
    write_resource(resources, _deer_mount(2))

    result = rename("mounts/deer", "stag")

    assert (result.old_path, result.new_path) == ("mounts/deer", "mounts/stag")
    assert result.failed == []
    assert sorted(ref.resource_id for ref in result.updated) == [1, 2]
    assert {ref.kind for ref in result.updated} == {"model_folder"}
    assert not (resource_workspace["sources"] / "mounts" / "deer").exists()
    for mount_id in (1, 2):
        reloaded = load_resource("mount", mount_id)
        assert reloaded is not None and reloaded.model_folder == "stag"
        assert _yaml_names(resources, mount_id) == [f"{mount_id:04d}-stag.yaml"]


def test_rename_folder_case_only_keeps_single_yaml_copy(
    resource_workspace: dict[str, Path],
) -> None:
    sources = resource_workspace["sources"]
    _mount_dir(sources, "Deer")
    write_resource(resource_workspace["resources"], _deer_mount(1, model_folder="Deer"))

    result = rename("mounts/Deer", "deer")

    assert result.new_path == "mounts/deer"
    assert [p.name for p in (sources / "mounts").iterdir()] == ["deer"]
    reloaded = load_resource("mount", 1)
    assert reloaded is not None and reloaded.model_folder == "deer"
    assert len(_yaml_names(resource_workspace["resources"], 1)) == 1


def test_rename_folder_conflicts_with_existing_target(
    resource_workspace: dict[str, Path],
) -> None:
    sources = resource_workspace["sources"]
    _mount_dir(sources)
    _mount_dir(sources, "stag")
    write_resource(resource_workspace["resources"], _deer_mount(1))

    with pytest.raises(SourceFileConflictError) as excinfo:
        rename("mounts/deer", "stag")

    assert excinfo.value.reason == "exists"
    reloaded = load_resource("mount", 1)
    assert reloaded is not None and reloaded.model_folder == "deer"


def test_rename_unreferenced_folder_touches_no_yaml(
    resource_workspace: dict[str, Path],
) -> None:
    _mount_dir(resource_workspace["sources"], "AllianceLionMount")

    result = rename("mounts/AllianceLionMount", "LionMount")

    assert result.new_path == "mounts/LionMount"
    assert result.updated == [] and result.failed == []


# -- rename：文件 ------------------------------------------------------------------


def test_rename_m2_case_only_syncs_model_name_tail(
    resource_workspace: dict[str, Path],
) -> None:
    deer = _mount_dir(resource_workspace["sources"])
    write_m2(deer / "Deer.m2")
    write_resource(resource_workspace["resources"], _deer_mount(1))
    assert inspect("mounts/deer/Deer.m2").type == "file"

    result = rename("mounts/deer/Deer.m2", "deer.m2")

    assert [(ref.kind, ref.resource_id) for ref in result.updated] == [("model_name", 1)]
    reloaded = load_resource("mount", 1)
    assert reloaded is not None
    assert reloaded.dbc.creature_model_data.model_name == "creature\\deer.m2"
    assert [p.name for p in deer.iterdir()] == ["deer.m2"]


def test_rename_m2_or_companion_to_new_stem_rejected(
    resource_workspace: dict[str, Path],
) -> None:
    deer = _mount_dir(resource_workspace["sources"])
    write_m2(deer / "Deer.m2")
    write_skin(deer / "Deer00.skin")
    write_resource(resource_workspace["resources"], _deer_mount(1))

    with pytest.raises(SourceFileConflictError) as excinfo:
        rename("mounts/deer/Deer.m2", "Steed.m2")
    assert excinfo.value.reason == "stem_locked"
    with pytest.raises(SourceFileConflictError) as excinfo:
        rename("mounts/deer/Deer00.skin", "Steed00.skin")
    assert excinfo.value.reason == "stem_locked"
    with pytest.raises(SourceFileNameInvalidError):
        rename("mounts/deer/Deer.m2", "deer.mdl")

    companion = rename("mounts/deer/Deer00.skin", "DEER00.skin")
    assert companion.updated == [] and companion.failed == []
    assert "DEER00.skin" in [p.name for p in deer.iterdir()]


def test_rename_texture_referenced_by_slot_updates_variation(
    resource_workspace: dict[str, Path],
) -> None:
    deer = _mount_dir(resource_workspace["sources"])
    (deer / "Deer.blp").write_bytes(b"BLP1")
    write_m2(deer / "Horse.m2", textures=[(0, "Other.blp")])
    write_resource(resource_workspace["resources"], _deer_mount(1))

    result = rename("mounts/deer/Deer.blp", "Stag.blp")

    assert [(ref.kind, ref.field) for ref in result.updated] == [
        ("texture_variation", "texture_variation_1")
    ]
    reloaded = load_resource("mount", 1)
    assert reloaded is not None
    assert reloaded.dbc.creature_display_info.texture_variation_1 == "Stag"


def test_rename_texture_embedded_in_sibling_m2_rejected(
    resource_workspace: dict[str, Path],
) -> None:
    deer = _mount_dir(resource_workspace["sources"])
    (deer / "Deer.blp").write_bytes(b"BLP1")
    write_m2(deer / "Deer.m2", textures=[(0, "deer.blp")])
    write_resource(resource_workspace["resources"], _deer_mount(1))

    with pytest.raises(SourceFileConflictError) as excinfo:
        rename("mounts/deer/Deer.blp", "Stag.blp")
    assert excinfo.value.reason == "stem_locked"

    case_only = rename("mounts/deer/Deer.blp", "deer.blp")
    assert [ref.kind for ref in case_only.updated] == ["texture_variation"]
    assert "deer.blp" in [p.name for p in deer.iterdir()]


def test_rename_unreferenced_texture_only_allows_case_change(
    resource_workspace: dict[str, Path],
) -> None:
    deer = _mount_dir(resource_workspace["sources"])
    (deer / "Extra.blp").write_bytes(b"BLP1")
    write_resource(resource_workspace["resources"], _deer_mount(1))

    with pytest.raises(SourceFileConflictError) as excinfo:
        rename("mounts/deer/Extra.blp", "Other.blp")
    assert excinfo.value.reason == "stem_locked"

    result = rename("mounts/deer/Extra.blp", "extra.blp")
    assert result.updated == [] and result.failed == []


def test_rename_texture_blocked_when_sibling_m2_unparsable(
    resource_workspace: dict[str, Path],
) -> None:
    deer = _mount_dir(resource_workspace["sources"])
    (deer / "Deer.blp").write_bytes(b"BLP1")
    (deer / "Broken.m2").write_bytes(b"")
    write_resource(resource_workspace["resources"], _deer_mount(1))

    with pytest.raises(SourceFileConflictError) as excinfo:
        rename("mounts/deer/Deer.blp", "Stag.blp")
    assert excinfo.value.reason == "stem_locked"


# -- YAML 改写失败 -----------------------------------------------------------------


def test_yaml_write_failure_is_reported_without_rollback(
    resource_workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    _mount_dir(resource_workspace["sources"])
    resources = resource_workspace["resources"]
    write_resource(resources, _deer_mount(1))
    write_resource(resources, _deer_mount(2))
    real_save = source_files.save_resource

    def flaky_save(resource: Mount, **kwargs: object) -> Path:
        if resource.id == 2:
            raise OSError("disk full")
        return real_save(resource, **kwargs)

    monkeypatch.setattr(source_files, "save_resource", flaky_save)

    result = rename("mounts/deer", "stag")

    assert (resource_workspace["sources"] / "mounts" / "stag").is_dir()
    assert [ref.resource_id for ref in result.updated] == [1]
    assert [(f.resource_type, f.resource_id) for f in result.failed] == [("mount", 2)]
    intact = load_resource("mount", 2)
    assert intact is not None and intact.model_folder == "deer"


# -- delete ------------------------------------------------------------------------


def test_delete_referenced_target_requires_acknowledgement(
    resource_workspace: dict[str, Path],
) -> None:
    _mount_dir(resource_workspace["sources"])
    write_resource(resource_workspace["resources"], _deer_mount(1))

    with pytest.raises(SourceFileConflictError) as excinfo:
        delete("mounts/deer")
    assert excinfo.value.reason == "has_references"
    assert (resource_workspace["sources"] / "mounts" / "deer").is_dir()

    result = delete("mounts/deer", acknowledge=True)

    assert result.path == "mounts/deer"
    assert result.trash_path.startswith("trash/") and result.trash_path.endswith("/mounts/deer")
    assert (resource_workspace["root"] / result.trash_path).is_dir()
    assert not (resource_workspace["sources"] / "mounts" / "deer").exists()
    reloaded = load_resource("mount", 1)
    assert reloaded is not None and reloaded.model_folder == "deer"


def test_delete_unreferenced_target_keeps_relative_layout_in_trash(
    resource_workspace: dict[str, Path],
) -> None:
    old = resource_workspace["sources"] / "mounts" / "AllianceLionMount"
    (old / "sub").mkdir(parents=True)
    (old / "sub" / "Lion.m2").write_bytes(b"")

    result = delete("mounts/AllianceLionMount")

    trashed = resource_workspace["root"] / result.trash_path / "sub" / "Lion.m2"
    assert trashed.read_bytes() == b""
    assert not old.exists()


def test_delete_rejects_trash_collision(
    resource_workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    (resource_workspace["sources"] / "mounts").mkdir()
    monkeypatch.setattr(source_files, "datetime", _FixedClock)
    target = resource_workspace["sources"] / "mounts" / "notes.txt"
    target.write_text("a", encoding="utf-8")

    first = delete("mounts/notes.txt")
    assert first.trash_path == "trash/20261222_120000/mounts/notes.txt"

    target.write_text("b", encoding="utf-8")
    with pytest.raises(SourceFileConflictError) as excinfo:
        delete("mounts/notes.txt")
    assert excinfo.value.reason == "exists"
    assert target.exists()
