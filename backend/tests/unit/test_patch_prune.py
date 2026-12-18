"""DBC 非阵容行修剪与模块目录清理的单元测试。"""

from __future__ import annotations

import struct
import warnings
from datetime import datetime
from pathlib import Path

import pytest

from app.patches.errors import MountPatchBuilderError
from app.patches.mount_builder import _prune
from app.schemas.resource import AddedStatus, DebugStatus, Mount
from tests.factories import make_mount
from wow_dbc_tool import DBCFile
from wow_dbc_tool.schema.field_def import FieldDef


def _mount(
    mount_id: int,
    *,
    model_folder: str = "testmount",
    cmd_id: int = 104000,
    cdi_id: int = 140000,
    spell_id: int = 80000,
    item_id: int = 91000,
    added: AddedStatus = AddedStatus.TESTING,
) -> Mount:
    """构造调试通过的坐骑，added 决定是否在阵容。"""
    name = f"测试坐骑{mount_id}"
    return make_mount(
        mount_id,
        model_folder=model_folder,
        preview_image=None,
        debug_status=DebugStatus.PASSED,
        added_status=added,
        official_db={"name": name, "spell_icon_name": "inv_test", "icon_name": "inv_test"},
        dbc={
            "creature_model_data": {
                "id": cmd_id,
                "flags": 2,
                "model_name": rf"creature\test\test{mount_id}.m2",
                "model_scale": 1.0,
                "collision_width": 1.0,
                "collision_height": 1.0,
                "mount_height": 1.0,
            },
            "creature_display_info": {
                "id": cdi_id,
                "model_id": cmd_id,
                "sound_id": 0,
                "extra_display_information_id": 0,
                "scale": 1.0,
                "opacity": 255,
                "texture_variation_1": "",
                "texture_variation_2": "",
                "texture_variation_3": "",
            },
            "spell": {
                "id": spell_id,
                "name": name,
                "description": "测试。",
                "visual_id": 9140000,
                "icon_id": 14357,
            },
            "item": {
                "id": item_id,
                "class": 15,
                "subclass": 5,
                "material": -1,
                "quality": 4,
                "display_id": 95357,
                "inventory_type": 0,
                "sheath": 0,
            },
        },
        db={
            "creature_template": {
                "entry": 9140000 + mount_id,
                "name": name,
                "faction": 35,
                "type": 1,
                "unit_class": 1,
                "unit_flags2": 2048,
            },
            "creature_model_info": {
                "display_id": cdi_id,
                "bounding_radius": 0.0,
                "combat_reach": 0.0,
                "gender": 2,
                "display_id_other_gender": 0,
            },
            "item_template": {
                "entry": item_id,
                "name": name,
                "displayid": 95357,
                "spellid_2": spell_id,
                "Quality": 4,
                "AllowableClass": -1,
                "AllowableRace": 2047,
            },
        },
        mount_type="陆地坐骑",
        star_rating="三星",
        subtype="测试",
    )


def _make_dbc(path: Path, ids: list[int]) -> None:
    """用最小 schema 写出一个 DBC 文件。

    列布局与注册表 schema 的前三列（ID@0 / Flags@4 / 首个字符串列@8）对齐：
    ``DBCFile(path)`` 重载时按文件名取注册表 schema，首字符串列偏移必须落在
    记录内，否则 save 重建字符串块时会把记录撑大。
    """
    schema = [
        FieldDef("ID", "uint32", 0),
        FieldDef("Flags", "uint32", 4),
        FieldDef("ModelName", "string", 8),
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<4sIIII", b"WDBC", 0, len(schema), 4 * len(schema), 1) + b"\x00")
    dbc = DBCFile(path, schema=schema)
    dbc.load()
    with warnings.catch_warnings():
        # 注册表 schema 的 ModelScale 等列为 0 会触发工具的除零提醒，测试数据无关
        warnings.simplefilter("ignore", UserWarning)
        for rid in ids:
            dbc.add(ID=rid, ModelName=f"creature\\test\\m{rid}.m2")
    dbc.save(path)


def _read_ids(path: Path) -> list[int]:
    dbc = DBCFile(path)
    dbc.load()
    return [int(record.get("ID")) for record in dbc.records]


# ---------------------------------------------------------------------------
# DBC 修剪
# ---------------------------------------------------------------------------


def test_compute_prune_plan_splits_delete_missing_protected(tmp_path: Path) -> None:
    """待删 = 非阵容声明 − 阵容声明 − 官方段；再按源表现存拆成 delete / missing。"""
    lineup = [_mount(1, cmd_id=104001, cdi_id=140001, spell_id=80001, item_id=91001)]
    built = _mount(
        2, cmd_id=104002, cdi_id=140002, spell_id=80002, item_id=91002, added=AddedStatus.NOT_ADDED
    )
    never_built = _mount(
        3, cmd_id=104003, cdi_id=140003, spell_id=80003, item_id=91003, added=AddedStatus.NOT_ADDED
    )
    official = _mount(
        4, cmd_id=4000, cdi_id=4000, spell_id=5000, item_id=44151, added=AddedStatus.NOT_ADDED
    )
    shares_lineup_ids = _mount(5, cmd_id=104001, cdi_id=140001, spell_id=80001, item_id=91001)
    wow_dbc_dir = tmp_path / "wow-dbc"
    _make_dbc(wow_dbc_dir / "CreatureModelData.dbc", [104001, 104002])
    _make_dbc(wow_dbc_dir / "Spell.dbc", [80001, 80002])

    plan = _prune.compute_prune_plan(
        lineup, [built, never_built, official, shares_lineup_ids], wow_dbc_dir
    )

    assert set(plan.tables) == {
        "CreatureModelData.dbc",
        "CreatureDisplayInfo.dbc",
        "Spell.dbc",
        "Item.dbc",
    }
    cmd = plan.tables["CreatureModelData.dbc"]
    assert cmd.delete_ids == [104002]
    assert cmd.missing_ids == [104003]
    assert cmd.protected_ids == [4000]
    spell = plan.tables["Spell.dbc"]
    assert spell.delete_ids == [80002]
    assert spell.missing_ids == [80003]
    assert spell.protected_ids == [5000]
    cdi = plan.tables["CreatureDisplayInfo.dbc"]
    assert cdi.delete_ids == []
    assert cdi.missing_ids == [140002, 140003]
    assert cdi.protected_ids == [4000]
    item = plan.tables["Item.dbc"]
    assert item.delete_ids == []
    assert item.missing_ids == [91002, 91003]
    assert item.protected_ids == [44151]

    # 作用域含源表本就没有的行：它们可能还在档案链里，重跑发布时不能被并回
    assert plan.retired_auto == {
        "CreatureModelData.dbc": [104002, 104003],
        "CreatureDisplayInfo.dbc": [140002, 140003],
        "Spell.dbc": [80002, 80003],
        "Item.dbc": [91002, 91003],
    }
    assert plan.to_dict()["Spell.dbc"] == {
        "delete_ids": [80002],
        "missing_ids": [80003],
        "protected_ids": [5000],
        "publisher_ids": [],
    }


def test_compute_prune_plan_keeps_publisher_rows(tmp_path: Path) -> None:
    """非阵容 YAML 声明的 ID 若在发行方基线里：不删、不入作用域，只报告。"""
    lineup = [_mount(1, cmd_id=104001, cdi_id=140001, spell_id=80001, item_id=91001)]
    failed = _mount(
        2, cmd_id=104002, cdi_id=140002, spell_id=80002, item_id=91002, added=AddedStatus.NOT_ADDED
    )
    wow_dbc_dir = tmp_path / "wow-dbc"
    _make_dbc(wow_dbc_dir / "CreatureModelData.dbc", [104001, 104002])
    _make_dbc(wow_dbc_dir / "Spell.dbc", [80001, 80002])

    plan = _prune.compute_prune_plan(
        lineup,
        [failed],
        wow_dbc_dir,
        publisher={"CreatureModelData.dbc": {104002}, "Item.dbc": {91002}},
    )

    cmd = plan.tables["CreatureModelData.dbc"]
    assert (cmd.delete_ids, cmd.missing_ids, cmd.publisher_ids) == ([], [], [104002])
    assert plan.tables["Item.dbc"].publisher_ids == [91002]
    assert plan.tables["Item.dbc"].missing_ids == []
    spell = plan.tables["Spell.dbc"]
    assert spell.delete_ids == [80002] and spell.publisher_ids == []
    assert plan.retired_auto == {
        "CreatureDisplayInfo.dbc": [140002],
        "Spell.dbc": [80002],
    }


def test_publisher_table_ids_reads_publisher_copies(tmp_path: Path) -> None:
    """发行方 ID 取自 scope=publisher 的档案副本；无副本的表不出现。"""

    class _State:
        def __init__(self, path: Path) -> None:
            self.path = path
            self.calls: list[tuple[str, str]] = []

        def resolve_dbc_copies(self, table: str, *, scope: str = "publisher") -> list[object]:
            self.calls.append((table, scope))
            return [object()] if table == "Item.dbc" else []

        def extract_table(self, copy: object, name: str | None = None) -> Path:
            assert name == "Item.dbc"
            return self.path

    # 两条记录（ID + 一个占位字段）、空字符串块的最小 WDBC
    table = tmp_path / "Item.dbc"
    table.write_bytes(
        struct.pack("<4sIIII", b"WDBC", 2, 2, 8, 1)
        + struct.pack("<II", 90008, 0)
        + struct.pack("<II", 56806, 0)
        + b"\x00"
    )

    result = _prune.publisher_table_ids(["Item.dbc", "Spell.dbc"], _State(table))  # type: ignore[arg-type]

    assert result == {"Item.dbc": {90008, 56806}}


def test_apply_prune_deletes_rows_and_sorts_by_id(tmp_path: Path) -> None:
    """删除计划行后写出按 ID 升序的文件。"""
    path = tmp_path / "CreatureModelData.dbc"
    _make_dbc(path, [104003, 104001, 104002])
    plan = _prune.PrunePlan(
        tables={
            "CreatureModelData.dbc": _prune.TablePrunePlan(
                dbc_file="CreatureModelData.dbc", delete_ids=[104002]
            )
        }
    )

    deleted = _prune.apply_prune(plan, wow_dbc_dir=tmp_path)

    assert deleted == {"CreatureModelData.dbc": 1}
    assert _read_ids(path) == [104001, 104003]


def test_apply_prune_dry_run_counts_without_writing(tmp_path: Path) -> None:
    """dry_run 只返回预期行数，文件字节不变；无删除行的表不出现在结果里。"""
    path = tmp_path / "CreatureModelData.dbc"
    _make_dbc(path, [104001, 104002])
    before = path.read_bytes()
    plan = _prune.PrunePlan(
        tables={
            "CreatureModelData.dbc": _prune.TablePrunePlan(
                dbc_file="CreatureModelData.dbc", delete_ids=[104001, 104002]
            ),
            "Spell.dbc": _prune.TablePrunePlan(dbc_file="Spell.dbc", delete_ids=[]),
        }
    )

    deleted = _prune.apply_prune(plan, dry_run=True, wow_dbc_dir=tmp_path)

    assert deleted == {"CreatureModelData.dbc": 2}
    assert path.read_bytes() == before
    assert _prune.apply_prune(plan, wow_dbc_dir=tmp_path) == {"CreatureModelData.dbc": 2}
    assert _read_ids(path) == []


def test_apply_prune_skips_tables_without_deletes(tmp_path: Path) -> None:
    plan = _prune.PrunePlan(tables={"Spell.dbc": _prune.TablePrunePlan(dbc_file="Spell.dbc")})
    assert _prune.apply_prune(plan, wow_dbc_dir=tmp_path) == {}


def test_apply_prune_count_mismatch_aborts_without_writing(tmp_path: Path) -> None:
    """源表在计划后发生变化时中止，未写出文件。"""
    path = tmp_path / "CreatureModelData.dbc"
    _make_dbc(path, [104001])
    before = path.read_bytes()
    plan = _prune.PrunePlan(
        tables={
            "CreatureModelData.dbc": _prune.TablePrunePlan(
                dbc_file="CreatureModelData.dbc", delete_ids=[104001, 104999]
            )
        }
    )

    with pytest.raises(MountPatchBuilderError, match="实际删除 1 行"):
        _prune.apply_prune(plan, wow_dbc_dir=tmp_path)

    assert path.read_bytes() == before


# ---------------------------------------------------------------------------
# 模块目录清理
# ---------------------------------------------------------------------------


def _make_mounts_dir(root: Path, names: list[str]) -> None:
    for name in names:
        entry = root / name
        if "." in name:
            entry.parent.mkdir(parents=True, exist_ok=True)
            entry.write_text("-- sql\n", encoding="utf-8")
            continue
        entry.mkdir(parents=True)
        (entry / "0001_mount_add.sql").write_text("-- sql\n", encoding="utf-8")


def _cleanup_plan(tmp_path: Path) -> tuple[_prune.ModuleCleanupPlan, Path, Path]:
    mounts_dir = tmp_path / "mounts"
    backups_root = tmp_path / "backups"
    names = [
        "0000_debug_triage",
        "0003_testmount",
        "0003_staleslug",
        "0005_testmount",
        "0466_testmount",
        "notes.txt",
        "misc",
    ]
    _make_mounts_dir(mounts_dir, names)
    lineup = [_mount(3)]
    all_mounts = [_mount(3), _mount(5, added=AddedStatus.NOT_ADDED)]
    plan = _prune.plan_module_cleanup(mounts_dir, lineup, all_mounts, backups_root=backups_root)
    return plan, mounts_dir, backups_root


def test_plan_module_cleanup_classifies_dirs(tmp_path: Path) -> None:
    """目录名 ^\\d{4}_：id 0 与不匹配的目录保留；无 YAML / 非阵容 / slug 过期分别归类。"""
    plan, _, backups_root = _cleanup_plan(tmp_path)

    assert plan.keep_dirs == ["0000_debug_triage", "0003_testmount", "misc"]
    assert plan.delete_dirs == {
        "0003_staleslug": "stale_slug",
        "0005_testmount": "not_in_lineup",
        "0466_testmount": "no_yaml",
    }
    assert plan.first_run is True
    assert plan.backup_dir == backups_root / f"mcc-release-split-{datetime.now():%Y%m%d}"
    as_dict = plan.to_dict()
    assert as_dict["delete"] == {
        "no_yaml": ["0466_testmount"],
        "not_in_lineup": ["0005_testmount"],
        "stale_slug": ["0003_staleslug"],
    }
    assert as_dict["delete_count"] == 3
    assert as_dict["keep_count"] == 3
    assert as_dict["first_run"] is True
    assert as_dict["backup_dir"] == str(plan.backup_dir)


def test_plan_module_cleanup_first_run_flag_follows_marker(tmp_path: Path) -> None:
    """备份根目录已有分流标记 → 非首跑，不再建备份目录。"""
    _, mounts_dir, backups_root = _cleanup_plan(tmp_path)
    backups_root.mkdir()
    (backups_root / ".release-split-initialized").write_text("done\n", encoding="utf-8")

    plan = _prune.plan_module_cleanup(
        mounts_dir, [_mount(3)], [_mount(3)], backups_root=backups_root
    )

    assert plan.first_run is False
    assert plan.backup_dir is None
    assert plan.to_dict()["backup_dir"] is None


def test_plan_module_cleanup_missing_dir_is_noop(tmp_path: Path) -> None:
    plan = _prune.plan_module_cleanup(
        tmp_path / "absent", [_mount(3)], [_mount(3)], backups_root=tmp_path / "backups"
    )
    assert plan.delete_dirs == {}
    assert plan.keep_dirs == []


def test_apply_module_cleanup_first_run_moves_to_backup(tmp_path: Path) -> None:
    """首跑把待删目录整体移入备份目录并写标记，保留目录原地不动。"""
    plan, mounts_dir, backups_root = _cleanup_plan(tmp_path)
    assert plan.backup_dir is not None
    doomed = sorted(plan.delete_dirs)
    kept = list(plan.keep_dirs)

    result = _prune.apply_module_cleanup(plan)

    assert result == {"moved": doomed, "backup_dir": str(plan.backup_dir)}
    for name in doomed:
        assert not (mounts_dir / name).exists()
        assert (plan.backup_dir / name / "0001_mount_add.sql").is_file()
    for name in kept:
        assert (mounts_dir / name).is_dir()
    assert (backups_root / ".release-split-initialized").is_file()


def test_apply_module_cleanup_later_runs_remove(tmp_path: Path) -> None:
    """标记存在时直接 rmtree，不产生备份。"""
    _, mounts_dir, backups_root = _cleanup_plan(tmp_path)
    backups_root.mkdir()
    (backups_root / ".release-split-initialized").write_text("done\n", encoding="utf-8")
    plan = _prune.plan_module_cleanup(
        mounts_dir, [_mount(3)], [_mount(3)], backups_root=backups_root
    )
    doomed = sorted(plan.delete_dirs)

    result = _prune.apply_module_cleanup(plan)

    assert result == {"removed": doomed}
    for name in doomed:
        assert not (mounts_dir / name).exists()
    assert list(backups_root.iterdir()) == [backups_root / ".release-split-initialized"]


def test_apply_module_cleanup_dry_run_touches_nothing(tmp_path: Path) -> None:
    """dry_run 只给出预期动作清单，目录与标记都不变。"""
    plan, mounts_dir, backups_root = _cleanup_plan(tmp_path)
    doomed = sorted(plan.delete_dirs)

    assert _prune.apply_module_cleanup(plan, dry_run=True) == {"would_move": doomed}
    for name in doomed:
        assert (mounts_dir / name).is_dir()
    assert not backups_root.exists()

    backups_root.mkdir()
    (backups_root / ".release-split-initialized").write_text("done\n", encoding="utf-8")
    later = _prune.plan_module_cleanup(
        mounts_dir, [_mount(3)], [_mount(3)], backups_root=backups_root
    )
    assert _prune.apply_module_cleanup(later, dry_run=True) == {"would_remove": doomed}
    for name in doomed:
        assert (mounts_dir / name).is_dir()


def test_apply_module_cleanup_nothing_to_do_keeps_first_run(tmp_path: Path) -> None:
    """没有待删目录时不写标记：首跑状态留给真正需要分流的那次。"""
    _, mounts_dir, backups_root = _cleanup_plan(tmp_path)
    for name in ("0003_staleslug", "0005_testmount", "0466_testmount"):
        (mounts_dir / name / "0001_mount_add.sql").unlink()
        (mounts_dir / name).rmdir()
    plan = _prune.plan_module_cleanup(
        mounts_dir, [_mount(3)], [_mount(3)], backups_root=backups_root
    )

    assert _prune.apply_module_cleanup(plan) == {"moved": []}
    assert not (backups_root / ".release-split-initialized").exists()
