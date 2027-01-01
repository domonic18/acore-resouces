"""变装 SQL/DBC 计划、SQL 生成与任务校验单元测试。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.patches import mount_builder as mpb
from app.patches.exporter import build_dbc_plan, build_sql_plan
from app.patches.mount_builder import _costume_checks, _validation
from app.schemas.drop import DropInfo
from app.schemas.patch import SqlPlan
from tests.factories import make_costume, make_job_context
from tests.unit.test_mount_builder_plans import (
    _patch_spell_record,
    _patch_sql_dirs,
    _sql_status,
)


def _record(plan: SqlPlan, table_name: str) -> dict[str, Any]:
    """取 SQL 计划中某表首条记录的 dict 形态。"""
    table = next(t for t in plan.tables if t.name == table_name)
    return table.records[0]


def _check(result: mpb.JobValidation, name: str) -> mpb.ValidationResult:
    """按 name 取任务校验中的一条结果。"""
    return next(c for c in result.checks if c.name == name)


def _stub_display_record(
    monkeypatch: pytest.MonkeyPatch,
    display_id: int,
    record: dict[str, Any] | None,
    extra: dict[tuple[str, int], dict[str, Any]] | None = None,
) -> None:
    """桩住 _validation 与 _costume_checks 的 DBC 记录查询（未登记键返回 None）。"""
    stubs: dict[tuple[str, int], dict[str, Any]] = dict(extra or {})
    if record is not None:
        stubs[("CreatureDisplayInfo.dbc", display_id)] = record
    _patch_spell_record(monkeypatch, 0, None, extra=stubs)
    monkeypatch.setattr(_costume_checks, "record_by_id", _validation.record_by_id)


def test_sql_plan_native_drop_only_three_tables() -> None:
    """原生款只生成 item_template / costume / 掉落表三张；无 creature_*。"""
    plan = build_sql_plan(make_costume(1))
    assert [t.name for t in plan.tables] == [
        "item_template",
        "costume",
        "creature_loot_template",
    ]

    item = _record(plan, "item_template")
    assert next(iter(item)) == "entry"
    assert item["entry"] == 97001
    assert item["spellid_1"] == 18282
    assert item["spelltrigger_1"] == 0
    assert item["spellcharges_1"] == 0
    assert item["spellcooldown_1"] == -1
    assert item["spellid_2"] == 0
    assert item["spelltrigger_2"] == 0
    assert item["Quality"] == 3
    assert item["maxcount"] == 1
    assert item["Material"] == 7
    assert item["RequiredSkill"] == 0
    assert "Flags" not in item

    assert _record(plan, "costume") == {
        "item_entry": 97001,
        "display_id": 16174,
        "sound_id": 8910,
        "scale": 1.0,
        "duration": 3600,
        "cooldown": 30,
    }

    loot = _record(plan, "creature_loot_template")
    assert loot["Entry"] == 16028
    assert loot["Item"] == 97001
    assert loot["Chance"] == 3.0
    assert loot["MinCount"] == 1
    assert loot["MaxCount"] == 1
    assert loot["LootMode"] == 1


def test_sql_plan_vendor_channel() -> None:
    """仅有商人渠道时出 npc_vendor 行；extended_cost 省略 = 0，给出即写入。"""
    plan = build_sql_plan(make_costume(1, drop={"source": "creature"}, vendor={"npc_entry": 32216}))
    assert [t.name for t in plan.tables] == ["item_template", "costume", "npc_vendor"]
    assert _record(plan, "npc_vendor") == {
        "entry": 32216,
        "slot": 0,
        "item": 97001,
        "maxcount": 0,
        "incrtime": 0,
        "ExtendedCost": 0,
        "VerifiedBuild": 0,
    }

    priced = build_sql_plan(
        make_costume(
            1,
            drop={"source": "creature"},
            vendor={"npc_entry": 32216, "extended_cost": 7},
        )
    )
    assert _record(priced, "npc_vendor")["ExtendedCost"] == 7


def test_dbc_plan_item_only_unless_custom_model() -> None:
    """原生款只出 Item.dbc 一行；自定义模型才追加 CMD/CDI。"""
    native = build_dbc_plan(make_costume(1))
    assert [p.dbc_file for p in native.plans] == ["Item.dbc"]
    assert native.spell_profile == {"resource_type": "costume"}
    op = native.plans[0].operations[0]
    assert op.record_id == 97001
    assert op.fields["ID"] == 97001
    assert op.fields["ClassID"] == 0
    assert op.fields["SubclassID"] == 4
    assert op.fields["Material"] == 7
    assert op.fields["DisplayInfoID"] == 62832
    assert op.fields["InventoryType"] == 0
    assert op.fields["Sound_override_subclassID"] == -1

    custom = build_dbc_plan(make_costume(1, model_folder="lichking"))
    assert [p.dbc_file for p in custom.plans] == [
        "CreatureModelData.dbc",
        "CreatureDisplayInfo.dbc",
        "Item.dbc",
    ]
    cmd_op = custom.plans[0].operations[0]
    assert cmd_op.record_id == 120001
    assert cmd_op.fields["ModelName"] == "test.m2"
    cdi_op = custom.plans[1].operations[0]
    assert cdi_op.record_id == 160001
    assert cdi_op.fields["ModelID"] == 120001


def test_generate_sql_job_output_and_delete_semantics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """job 输出落 sql/ 两个文件；add 按主键 DELETE，loot 按 Item 删三张表。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    job_dir = tmp_path / "patch-jobs" / "costume_0001"
    ctx = make_job_context(job_dir, make_costume(1), monkeypatch)

    assert mpb.job_item_entry(ctx) == 97001
    result = mpb.generate_sql(ctx)
    assert [p.name for p in result.files] == ["0001_costume_add.sql", "0001_costume_loot.sql"]
    assert all(p.parent == job_dir / "sql" for p in result.files)

    add_text = result.files[0].read_text(encoding="utf-8")
    assert "-- mod-custom-content: 自定义变装：变装1" in add_text
    assert "DELETE FROM `item_template` WHERE `entry` = 97001;" in add_text
    assert "DELETE FROM `costume` WHERE `item_entry` = 97001;" in add_text
    assert "INSERT INTO `item_template`" in add_text
    assert "INSERT INTO `costume`" in add_text
    assert "creature_loot_template" not in add_text

    loot_text = result.files[1].read_text(encoding="utf-8")
    assert "-- mod-custom-content: 变装掉落：变装1" in loot_text
    for table in mpb.LOOT_TABLES:
        assert f"DELETE FROM `{table}` WHERE `Item` = 97001;" in loot_text
    assert "INSERT INTO `creature_loot_template`" in loot_text


def test_generate_sql_vendor_row_in_add_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """商人渠道只出 add 文件，npc_vendor 行按 (entry, item) 复合键 DELETE。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    resource = make_costume(1, drop={"source": "creature"}, vendor={"npc_entry": 32216})
    ctx = make_job_context(tmp_path / "patch-jobs" / "costume_0001", resource, monkeypatch)

    result = mpb.generate_sql(ctx)

    assert [p.name for p in result.files] == ["0001_costume_add.sql"]
    text = result.files[0].read_text(encoding="utf-8")
    assert "DELETE FROM `npc_vendor` WHERE `entry` = 32216 AND `item` = 97001;" in text
    assert "INSERT INTO `npc_vendor`" in text


def test_generate_sql_set_lootid_appends_backfill_to_loot_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """阵营首领款（drop.set_lootid）：loot 文件尾部回填 creature_template.lootid = entry。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    resource = make_costume(
        1, drop={"entry": 4968, "boss": "吉安娜", "rate": 0.005, "set_lootid": True}
    )
    ctx = make_job_context(tmp_path / "patch-jobs" / "costume_0001", resource, monkeypatch)

    result = mpb.generate_sql(ctx)

    add_text, loot_text = (p.read_text(encoding="utf-8") for p in result.files)
    backfill = (
        "UPDATE `creature_template` SET `lootid` = `entry` WHERE `entry` = 4968 AND `lootid` = 0;"
    )
    assert backfill in loot_text
    assert loot_text.index("INSERT INTO `creature_loot_template`") < loot_text.index(backfill)
    assert "lootid" not in add_text


def test_drop_set_lootid_requires_creature_entry() -> None:
    """set_lootid 只对 source=creature 且已填 entry 的挂点有效（YAML 与 API 同一校验）。"""
    assert DropInfo(entry=4968, set_lootid=True).set_lootid is True
    with pytest.raises(ValidationError, match="set_lootid"):
        DropInfo(set_lootid=True)
    with pytest.raises(ValidationError, match="set_lootid"):
        DropInfo(source="gameobject", entry=21764, set_lootid=True)


def test_drop_additional_requires_entry() -> None:
    """additional 追加挂点缺 entry 直接报校验错误。"""
    with pytest.raises(ValidationError, match="additional"):
        DropInfo(entry=15990, additional=[{"boss": "克尔苏加德（25N）"}])


def test_generate_sql_additional_drop_emits_two_loot_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """additional 追加挂点（同 Boss 多难度 entry）各生成一条 loot INSERT。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    resource = make_costume(
        1,
        drop={
            "entry": 15990,
            "boss": "克尔苏加德（10N）",
            "rate": 0.02,
            "additional": [{"entry": 30061, "boss": "克尔苏加德（25N）", "rate": 0.03}],
        },
    )
    ctx = make_job_context(tmp_path / "patch-jobs" / "costume_0001", resource, monkeypatch)

    result = mpb.generate_sql(ctx)

    _, loot_text = (p.read_text(encoding="utf-8") for p in result.files)
    assert "VALUES (15990, 97001, 0, 2.0, 0, 1, 0, 1, 1);" in loot_text
    assert "VALUES (30061, 97001, 0, 3.0, 0, 1, 0, 1, 1);" in loot_text
    assert loot_text.count("DELETE FROM `creature_loot_template` WHERE `Item` = 97001;") == 1


def test_generate_sql_additional_set_lootid_backfills_each_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """主挂点与 additional 挂点各自 set_lootid 时逐条回填 lootid。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    resource = make_costume(
        1,
        drop={
            "entry": 4968,
            "rate": 0.05,
            "set_lootid": True,
            "additional": [{"entry": 4950, "rate": 0.05, "set_lootid": True}],
        },
    )
    ctx = make_job_context(tmp_path / "patch-jobs" / "costume_0001", resource, monkeypatch)

    result = mpb.generate_sql(ctx)

    _, loot_text = (p.read_text(encoding="utf-8") for p in result.files)
    assert "WHERE `entry` = 4968 AND `lootid` = 0;" in loot_text
    assert "WHERE `entry` = 4950 AND `lootid` = 0;" in loot_text


def test_generate_sql_module_dir_uses_slug(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """module 输出目录名取资源短名：slug 优先，缺省回落目标名。"""
    sql_link_dir, _ = _patch_sql_dirs(tmp_path, monkeypatch)
    cases = [
        (
            make_costume(1, slug="orb-abomination", official_db={"name": "abomination"}),
            "0001_orb-abomination",
        ),
        (
            make_costume(2, official_db={"name": "nefarian"}),
            "0002_nefarian",
        ),
    ]
    for resource, expected_dir in cases:
        job_dir = tmp_path / "patch-jobs" / f"costume_{resource.id:04d}"
        ctx = make_job_context(job_dir, resource, monkeypatch)
        result = mpb.generate_sql(ctx, output="module")
        assert result.files
        assert all(p.parent == sql_link_dir / "costumes" / expected_dir for p in result.files)
        assert _sql_status(result, result.files[0]) == "written"


def test_validate_job_native_costume_passes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """原生款全部变装校验通过；不跑坐骑的 spellid_2 / 模型路径检查。"""
    ctx = make_job_context(tmp_path / "patch-jobs" / "costume_0001", make_costume(1), monkeypatch)
    _stub_display_record(monkeypatch, 16174, {"ID": 16174, "ModelID": 2229})

    result = mpb.validate_job(ctx, [])

    assert result.passed is True
    assert result.mount_name == "变装1"
    assert {c.name for c in result.checks} == {
        "costume_item_entry_chain",
        "costume_icon_display_matches",
        "costume_item_spec",
        "costume_item_quality",
        "costume_item_class_matches_item_dbc",
        "costume_channel_present",
        "costume_display_exists",
        "costume_model_dir_exists",
    }
    assert all(c.passed for c in result.checks)


def test_validate_job_item_quality_blue_or_purple(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """物品品质 4（紫）通过；非 3/4 取值失败。"""
    purple = make_costume(1)
    purple.db.item_template.Quality = 4
    ctx = make_job_context(tmp_path / "patch-jobs" / "costume_0001", purple, monkeypatch)
    _stub_display_record(monkeypatch, 16174, {"ID": 16174, "ModelID": 2229})
    assert _check(mpb.validate_job(ctx, []), "costume_item_quality").passed is True

    invalid = make_costume(1)
    invalid.db.item_template.Quality = 5
    ctx = make_job_context(tmp_path / "patch-jobs" / "costume_0001", invalid, monkeypatch)
    quality = _check(mpb.validate_job(ctx, []), "costume_item_quality")
    assert quality.passed is False
    assert quality.actual == 5


def test_validate_job_channel_missing_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """既无 drop 也无 vendor：costume_channel_present 失败，整体不通过。"""
    ctx = make_job_context(
        tmp_path / "patch-jobs" / "costume_0001",
        make_costume(1, drop={"source": "creature"}),
        monkeypatch,
    )
    _stub_display_record(monkeypatch, 16174, {"ID": 16174, "ModelID": 2229})

    result = mpb.validate_job(ctx, [])

    channel = _check(result, "costume_channel_present")
    assert channel.passed is False
    assert channel.severity == "error"
    assert channel.actual is None
    assert result.passed is False


def test_validate_job_dual_channel_only_warns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """默认 drop 加 vendor：单渠道口径只出 warning，不阻断整体通过。"""
    ctx = make_job_context(
        tmp_path / "patch-jobs" / "costume_0001",
        make_costume(1, vendor={"npc_entry": 32216}),
        monkeypatch,
    )
    _stub_display_record(monkeypatch, 16174, {"ID": 16174, "ModelID": 2229})

    result = mpb.validate_job(ctx, [])

    single = _check(result, "costume_channel_single_source")
    assert single.passed is False
    assert single.severity == "warning"
    assert result.passed is True


def test_validate_job_native_display_missing_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """原生形态 display 在源 CreatureDisplayInfo.dbc 查无此行：校验失败。"""
    ctx = make_job_context(tmp_path / "patch-jobs" / "costume_0001", make_costume(1), monkeypatch)
    _stub_display_record(monkeypatch, 16174, None)

    result = mpb.validate_job(ctx, [])

    assert _check(result, "costume_display_exists").passed is False
    assert result.passed is False


def test_validate_job_custom_model_checks_dir_and_display_link(
    resource_workspace: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """自定义模型：CDI→CMD 指向链与素材目录分别校验；补建目录与 MPQ 资产后通过。"""
    resource = make_costume(1, model_folder="lichking")
    ctx = make_job_context(tmp_path / "patch-jobs" / "costume_0001", resource, monkeypatch)
    _stub_display_record(
        monkeypatch,
        160001,
        {"ID": 160001, "ModelID": 120001},
        extra={("CreatureModelData.dbc", 120001): {"ModelName": r"creature\lichking\lichking.m2"}},
    )

    missing = mpb.validate_job(ctx, [])
    assert _check(missing, "costume_display_model_link").passed is True
    assert _check(missing, "costume_model_dir_exists").passed is False
    assert missing.passed is False

    (resource_workspace["sources"] / "costumes" / "lichking").mkdir(parents=True)
    assets = [Path(r"creature\lichking\lichking.m2")]
    ok = mpb.validate_job(ctx, assets)
    assert _check(ok, "costume_model_dir_exists").passed is True
    assert _check(ok, "creature_model_data_path_matches_mpq").passed is True
    assert ok.passed is True
