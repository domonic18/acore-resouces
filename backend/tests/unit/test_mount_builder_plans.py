"""补丁计划生成单元测试。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from app.core.config import settings
from app.dbc import query
from app.patches import mount_builder as mpb
from app.patches.exporter import (
    LOOT_TABLE_BY_SOURCE,
    build_assets_json,
    build_dbc_plan,
    build_sql_plan,
)
from app.patches.mount_builder import _feature_checks, _sql, _validation
from app.schemas.drop import DropInfo
from app.schemas.resource import AddedStatus, DebugStatus, Mount
from app.schemas.vehicle import VehicleAccessory, VehicleConfig
from tests.factories import make_item, make_job_context, make_npc, write_resource_job

_real_cmd = settings.wow_dbc_dir / "CreatureModelData.dbc"
_real_vehicle = settings.wow_dbc_dir / "Vehicle.dbc"
_requires_dbc_source = pytest.mark.skipif(
    not (_real_cmd.exists() and _real_vehicle.exists()),
    reason="缺少本地 wow-dbc DBC 源文件",
)


@pytest.fixture
def sample_mount() -> Mount:
    """构造一个样本坐骑资源。"""
    return Mount(
        id=3,
        model_folder="ardenwealdstagmount_test",
        preview_image=None,
        debug_status=DebugStatus.PASSED,
        added_status=AddedStatus.OFFICIAL,
        official_db={
            "name": "测试符文牡鹿",
            "spell_icon_name": "inv_ardenwealdstagmount_blue",
            "icon_name": "inv_ardenwealdstagmount_blue",
        },
        dbc={
            "creature_model_data": {
                "id": 4000,
                "flags": 2,
                "model_name": r"creature\ardenwealdstag\ardenwealdstagmount.m2",
                "model_scale": 1.0,
                "collision_width": 1.0,
                "collision_height": 1.0,
                "mount_height": 1.0,
            },
            "creature_display_info": {
                "id": 140000,
                "model_id": 4000,
                "sound_id": 0,
                "extra_display_information_id": 0,
                "scale": 1.0,
                "opacity": 255,
                "texture_variation_1": "ardenwealdstagmount_blue",
                "texture_variation_2": "",
                "texture_variation_3": "",
            },
            "spell": {
                "id": 80000,
                "name": "测试符文牡鹿",
                "description": "召唤或解散一头测试符文牡鹿。",
                "visual_id": 9140000,
                "icon_id": 14357,
            },
            "item": {
                "id": 91000,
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
                "entry": 9140000,
                "name": "测试符文牡鹿",
                "faction": 35,
                "type": 1,
                "unit_class": 1,
                "unit_flags2": 2048,
            },
            "creature_model_info": {
                "display_id": 140000,
                "bounding_radius": 0.0,
                "combat_reach": 0.0,
                "gender": 2,
                "display_id_other_gender": 0,
            },
            "item_template": {
                "entry": 91000,
                "name": "测试符文牡鹿",
                "displayid": 95357,
                "spellid_2": 80000,
                "Quality": 4,
                "AllowableClass": -1,
                "AllowableRace": 2047,
            },
        },
        mount_type="陆地坐骑",
        star_rating="三星",
        subtype="鹿",
    )


def test_build_dbc_plan_structure(sample_mount: Mount) -> None:
    """验证 dbc-plan 结构。"""
    plan = build_dbc_plan(sample_mount)

    assert plan.source_dbc_dir.endswith("data/wow-dbc/src/dbc")
    assert plan.output_dbc_dir == "output/dbc"
    assert plan.spell_profile["mount_type"] == "陆地坐骑"

    dbc_files = {p.dbc_file for p in plan.plans}
    assert dbc_files == {
        "CreatureModelData.dbc",
        "CreatureDisplayInfo.dbc",
        "Spell.dbc",
        "Item.dbc",
    }
    item_op = next(p for p in plan.plans if p.dbc_file == "Item.dbc").operations[0]
    assert item_op.fields["Sound_override_subclassID"] == -1
    cmd_op = next(p for p in plan.plans if p.dbc_file == "CreatureModelData.dbc").operations[0]
    assert cmd_op.fields["BloodID"] == 3
    assert cmd_op.fields["AttachedEffectScale"] == 1.0


def test_collect_dbc_operations_preserves_yaml_model_name(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CMD ModelName 采用 YAML 显式值透传，不做代码推导覆盖。"""
    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    grouped = mpb.collect_dbc_operations([ctx])
    cmd_ops = grouped["CreatureModelData.dbc"]
    assert len(cmd_ops) == 1
    _, op = cmd_ops[0]
    # model_folder=ardenwealdstagmount_test 与 model_name 的目录段 ardenwealdstag
    # 刻意不同：若发生推导覆盖，此处会变成 creature\ardenwealdstagmount_test\...
    assert op["fields"]["ModelName"] == r"creature\ardenwealdstag\ardenwealdstagmount.m2"


def test_build_dbc_plan_spell_fields(sample_mount: Mount) -> None:
    """验证 Spell.dbc 字段按 MCC 实测模板生成（挂载生物走 EffectMiscValue_1）。"""
    plan = build_dbc_plan(sample_mount)
    spell_plan = next(p for p in plan.plans if p.dbc_file == "Spell.dbc")
    op = spell_plan.operations[0]

    assert op.action == "add"
    assert op.record_id == 80000
    assert op.fields["ID"] == 80000
    assert op.fields["Mechanic"] == 21
    assert op.fields["EffectAura_1"] == 78
    assert op.fields["EffectMiscValue_1"] == 9140000
    assert op.fields["EffectAura_2"] == 32
    assert op.fields["EffectBasePoints_2"] == 99
    assert op.fields["SpellVisualID_1"] == 5160
    assert op.fields["Name_Lang_deDE"] == "测试符文牡鹿"
    # 逐字段核对自 live 的模板补全字段（Q10）
    assert op.fields["Attributes"] == 269844752
    assert op.fields["AttributesExC"] == 536870912
    assert op.fields["AttributesExF"] == 131072
    assert op.fields["InterruptFlags"] == 31
    assert op.fields["ProcChance"] == 101
    assert op.fields["DurationIndex"] == 21
    assert op.fields["RangeIndex"] == 1
    assert op.fields["EquippedItemClass"] == -1
    assert op.fields["EquippedItemSubclass"] == 1
    assert op.fields["ImplicitTargetA_2"] == 1
    assert op.fields["NameSubtext_Lang_Mask"] == 16712190
    assert op.fields["Description_Lang_Mask"] == 16712190
    assert op.fields["AuraDescription_Lang_deDE"] == "速度提高$s2%。"
    assert op.fields["AuraDescription_Lang_Mask"] == 16712190
    assert op.fields["EffectChainAmplitude_1"] == 1.0
    assert op.fields["SchoolMask"] == 1
    # 历史字段 visual_id 存的是生物 entry，绝不写入 SpellVisualID_1
    assert "EffectBasePoints_1" not in op.fields
    assert "EffectSpellClassMaskC_3" not in op.fields


def test_build_dbc_plan_spell_visual_id_override() -> None:
    """YAML spell_visual_id 覆盖 SpellVisualID_1（visual_id 仍走 EffectMiscValue_1）。"""
    mount = Mount(
        id=6,
        model_folder="visual_override_test",
        official_db={"name": "视觉覆盖测试"},
        dbc={
            "creature_model_data": {"id": 4003, "model_name": "test.m2"},
            "creature_display_info": {"id": 140003, "model_id": 4003},
            "spell": {
                "id": 80003,
                "name": "视觉覆盖测试",
                "visual_id": 9140006,
                "spell_visual_id": 12844,
            },
            "item": {"id": 91003, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140006}},
        mount_type="飞行坐骑",
    )
    plan = build_dbc_plan(mount)
    fields = next(p for p in plan.plans if p.dbc_file == "Spell.dbc").operations[0].fields
    assert fields["SpellVisualID_1"] == 12844
    assert fields["EffectMiscValue_1"] == 9140006


def test_build_dbc_plan_flying_aura_description() -> None:
    """飞行坐骑模板：飞行光环文本、语言掩码与额外效果字段。"""
    mount = Mount(
        id=4,
        model_folder="flying_test",
        official_db={"name": "飞行测试"},
        dbc={
            "creature_model_data": {"id": 4001, "model_name": "test.m2"},
            "creature_display_info": {"id": 140001, "model_id": 4001},
            "spell": {"id": 80001, "name": "飞行测试"},
            "item": {"id": 91001, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140001}},
        mount_type="飞行坐骑",
    )
    plan = build_dbc_plan(mount)
    fields = next(p for p in plan.plans if p.dbc_file == "Spell.dbc").operations[0].fields
    assert fields["AuraDescription_Lang_deDE"] == "飞行速度提高$s2%。"
    assert fields["AuraDescription_Lang_Mask"] == 16712188
    assert fields["NameSubtext_Lang_Mask"] == 16712188
    assert fields["StartRecoveryCategory"] == 133
    assert fields["ImplicitTargetA_3"] == 1
    assert fields["EffectBonusCoefficient_2"] == 1.0
    assert fields["EffectBonusCoefficient_3"] == 1.0
    assert "EquippedItemSubclass" not in fields


def test_build_dbc_plan_water_mount() -> None:
    """水上坐骑模板：水上行走光环、ExcludeCasterAuraSpell，且不写 Effect_3。"""
    mount = Mount(
        id=7,
        model_folder="water_test",
        official_db={"name": "水上测试"},
        dbc={
            "creature_model_data": {"id": 4004, "model_name": "test.m2"},
            "creature_display_info": {"id": 140004, "model_id": 4004},
            "spell": {"id": 80004, "name": "水上测试"},
            "item": {"id": 91004, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140007}},
        mount_type="水上坐骑",
    )
    plan = build_dbc_plan(mount)
    fields = next(p for p in plan.plans if p.dbc_file == "Spell.dbc").operations[0].fields
    assert fields["EffectBasePoints_1"] == -1
    assert fields["EffectAura_2"] == 58
    assert fields["EffectBasePoints_2"] == 59
    assert fields["EffectBasePoints_3"] == -1
    assert fields["ExcludeCasterAuraSpell"] == 44521
    assert fields["AuraDescription_Lang_deDE"] == "游泳速度提高$s2%。"
    assert fields["AuraDescription_Lang_Mask"] == 16712190
    assert fields.get("Effect_3", 0) != 6


def test_build_dbc_plan_description_autogenerated() -> None:
    """描述为空时按 mount_type 自动生成。"""
    mount = Mount(
        id=8,
        model_folder="no_desc_test",
        official_db={"name": "无描述测试"},
        dbc={
            "creature_model_data": {"id": 4005, "model_name": "test.m2"},
            "creature_display_info": {"id": 140005, "model_id": 4005},
            "spell": {"id": 80005, "name": "无描述测试"},
            "item": {"id": 91005, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140008}},
        mount_type="飞行坐骑",
    )
    plan = build_dbc_plan(mount)
    fields = next(p for p in plan.plans if p.dbc_file == "Spell.dbc").operations[0].fields
    assert fields["Description_Lang_deDE"] == (
        "召唤或解散一只可供骑乘的无描述测试。只能在外域或诺森德召唤这种坐骑。"
    )


def test_build_dbc_plan_flying_mount() -> None:
    """验证飞行坐骑模板：ExD 标志位、飞行光环与默认 280% 速度档。"""
    mount = Mount(
        id=4,
        model_folder="flying_test",
        official_db={"name": "飞行测试"},
        dbc={
            "creature_model_data": {"id": 4001, "model_name": "test.m2"},
            "creature_display_info": {"id": 140001, "model_id": 4001},
            "spell": {"id": 80001, "name": "飞行测试"},
            "item": {"id": 91001, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140001}},
        mount_type="飞行坐骑",
    )
    plan = build_dbc_plan(mount)
    spell_plan = next(p for p in plan.plans if p.dbc_file == "Spell.dbc")
    fields = spell_plan.operations[0].fields
    assert fields["AttributesExD"] == 67108864
    assert fields["EffectAura_2"] == 207
    assert fields["EffectBasePoints_2"] == 279
    assert fields["EffectAura_3"] == 32
    assert fields["EffectBasePoints_3"] == 99


def test_build_dbc_plan_flying_speed_override() -> None:
    """YAML flight_speed=310 时 EffectBasePoints_2 应为 309。"""
    mount = Mount(
        id=5,
        model_folder="flying_310_test",
        official_db={"name": "极速飞行测试"},
        dbc={
            "creature_model_data": {"id": 4002, "model_name": "test.m2"},
            "creature_display_info": {"id": 140002, "model_id": 4002},
            "spell": {"id": 80002, "name": "极速飞行测试", "flight_speed": 310},
            "item": {"id": 91002, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140002}},
        mount_type="飞行坐骑",
    )
    plan = build_dbc_plan(mount)
    spell_plan = next(p for p in plan.plans if p.dbc_file == "Spell.dbc")
    assert spell_plan.operations[0].fields["EffectBasePoints_2"] == 309


def test_build_dbc_plan_ground_speed_override() -> None:
    """陆地坐骑 speed=150 时 32 光环槽位应为 149；飞行坐骑则写入地面速度槽位。"""
    ground = Mount(
        id=6,
        model_folder="ground_speed_test",
        official_db={"name": "疾行测试"},
        dbc={
            "creature_model_data": {"id": 4003, "model_name": "test.m2"},
            "creature_display_info": {"id": 140003, "model_id": 4003},
            "spell": {"id": 80003, "name": "疾行测试", "speed": 150},
            "item": {"id": 91003, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140003}},
        mount_type="陆地坐骑",
    )
    plan = build_dbc_plan(ground)
    spell_plan = next(p for p in plan.plans if p.dbc_file == "Spell.dbc")
    fields = spell_plan.operations[0].fields
    assert fields["EffectAura_2"] == 32
    assert fields["EffectBasePoints_2"] == 149

    flying = Mount(
        id=7,
        model_folder="flying_speed_test",
        official_db={"name": "疾行测试飞行版"},
        dbc={
            "creature_model_data": {"id": 4003, "model_name": "test.m2"},
            "creature_display_info": {"id": 140003, "model_id": 4003},
            "spell": {
                "id": 80003,
                "name": "疾行测试飞行版",
                "speed": 100,
                "flight_speed": 310,
            },
            "item": {"id": 91003, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140003}},
        mount_type="飞行坐骑",
    )
    plan = build_dbc_plan(flying)
    spell_plan = next(p for p in plan.plans if p.dbc_file == "Spell.dbc")
    fields = spell_plan.operations[0].fields
    assert fields["EffectBasePoints_2"] == 309
    assert fields["EffectBasePoints_3"] == 99


def test_build_dbc_plan_swim_speed_override() -> None:
    """水上坐骑 swim_speed=120 时 58 光环槽位应为 119。"""
    mount = Mount(
        id=8,
        model_folder="swim_speed_test",
        official_db={"name": "迅游测试"},
        dbc={
            "creature_model_data": {"id": 4004, "model_name": "test.m2"},
            "creature_display_info": {"id": 140004, "model_id": 4004},
            "spell": {"id": 80004, "name": "迅游测试", "swim_speed": 120},
            "item": {"id": 91004, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140004}},
        mount_type="水上坐骑",
    )
    plan = build_dbc_plan(mount)
    spell_plan = next(p for p in plan.plans if p.dbc_file == "Spell.dbc")
    fields = spell_plan.operations[0].fields
    assert fields["EffectAura_2"] == 58
    assert fields["EffectBasePoints_2"] == 119


# ---------------------------------------------------------------------------
# 特性第三效果：水面行走 / 水下骑乘（工作流 03/04）
# ---------------------------------------------------------------------------


def test_build_dbc_plan_water_walk_ground_mount() -> None:
    """水面行走陆地坐骑：槽 3 追加 WATER_WALK(104)，槽 1/2 模板不变。"""
    mount = Mount(
        id=9,
        model_folder="water_walk_test",
        official_db={"name": "踏水测试"},
        dbc={
            "creature_model_data": {"id": 4005, "model_name": "test.m2"},
            "creature_display_info": {"id": 140005, "model_id": 4005},
            "spell": {"id": 80005, "name": "踏水测试"},
            "item": {"id": 91005, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140009}},
        mount_type="陆地坐骑",
        special_features=["水面行走"],
    )
    fields = (
        next(p for p in build_dbc_plan(mount).plans if p.dbc_file == "Spell.dbc")
        .operations[0]
        .fields
    )
    assert fields["EffectAura_1"] == 78
    assert fields["EffectAura_2"] == 32
    assert fields["EffectBasePoints_2"] == 99
    assert fields["Effect_3"] == 6
    assert fields["ImplicitTargetA_3"] == 1
    assert fields["EffectAura_3"] == 104
    assert fields["EffectBasePoints_3"] == -1


def test_build_dbc_plan_underwater_ground_mount_overrides_swim_speed() -> None:
    """水下骑乘陆地坐骑 swim_speed=100：槽 3 追加游泳光环且覆盖为 99。"""
    mount = Mount(
        id=10,
        model_folder="underwater_test",
        official_db={"name": "潜游测试"},
        dbc={
            "creature_model_data": {"id": 4006, "model_name": "test.m2"},
            "creature_display_info": {"id": 140006, "model_id": 4006},
            "spell": {"id": 80006, "name": "潜游测试", "swim_speed": 100},
            "item": {"id": 91006, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140010}},
        mount_type="陆地坐骑",
        special_features=["水下骑乘"],
    )
    fields = (
        next(p for p in build_dbc_plan(mount).plans if p.dbc_file == "Spell.dbc")
        .operations[0]
        .fields
    )
    assert fields["Effect_3"] == 6
    assert fields["EffectAura_3"] == 58
    assert fields["EffectBasePoints_3"] == 99


def test_build_dbc_plan_underwater_ground_mount_default_swim_speed() -> None:
    """水下骑乘陆地坐骑未配 swim_speed：槽 3 默认 +60%（BasePoints 59）。"""
    mount = Mount(
        id=11,
        model_folder="underwater_default_test",
        official_db={"name": "潜游默认测试"},
        dbc={
            "creature_model_data": {"id": 4007, "model_name": "test.m2"},
            "creature_display_info": {"id": 140007, "model_id": 4007},
            "spell": {"id": 80007, "name": "潜游默认测试"},
            "item": {"id": 91007, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140011}},
        mount_type="陆地坐骑",
        special_features=["水下骑乘"],
    )
    fields = (
        next(p for p in build_dbc_plan(mount).plans if p.dbc_file == "Spell.dbc")
        .operations[0]
        .fields
    )
    assert fields["EffectAura_3"] == 58
    assert fields["EffectBasePoints_3"] == 59


def test_build_dbc_plan_underwater_water_mount_no_slot3_append() -> None:
    """水下骑乘水上坐骑：模板槽 2 已带游泳光环，不追加槽 3，覆盖写槽 2。"""
    mount = Mount(
        id=12,
        model_folder="underwater_water_test",
        official_db={"name": "水上潜游测试"},
        dbc={
            "creature_model_data": {"id": 4008, "model_name": "test.m2"},
            "creature_display_info": {"id": 140008, "model_id": 4008},
            "spell": {"id": 80008, "name": "水上潜游测试", "swim_speed": 60},
            "item": {"id": 91008, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140012}},
        mount_type="水上坐骑",
        special_features=["水下骑乘"],
    )
    fields = (
        next(p for p in build_dbc_plan(mount).plans if p.dbc_file == "Spell.dbc")
        .operations[0]
        .fields
    )
    assert fields["EffectAura_2"] == 58
    assert fields["EffectBasePoints_2"] == 59
    assert "Effect_3" not in fields
    assert fields["EffectBasePoints_3"] == -1


def test_build_dbc_plan_dual_feature_slot3_conflict_raises() -> None:
    """地面坐骑同时标注水面行走与水下骑乘：第三效果槽位冲突报错。"""
    mount = Mount(
        id=13,
        model_folder="dual_feature_test",
        official_db={"name": "双特性测试"},
        dbc={
            "creature_model_data": {"id": 4009, "model_name": "test.m2"},
            "creature_display_info": {"id": 140009, "model_id": 4009},
            "spell": {"id": 80009, "name": "双特性测试"},
            "item": {"id": 91009, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140013}},
        mount_type="陆地坐骑",
        special_features=["水面行走", "水下骑乘"],
    )
    with pytest.raises(ValueError, match="第三效果槽位冲突"):
        build_dbc_plan(mount)


def test_build_dbc_plan_water_mount_untagged_regression() -> None:
    """无特性标签回归：水上坐骑模板不注入 Effect_3=6。"""
    mount = Mount(
        id=14,
        model_folder="untagged_water_test",
        official_db={"name": "无标签水上测试"},
        dbc={
            "creature_model_data": {"id": 4010, "model_name": "test.m2"},
            "creature_display_info": {"id": 140010, "model_id": 4010},
            "spell": {"id": 80010, "name": "无标签水上测试"},
            "item": {"id": 91010, "class": 15, "subclass": 5},
        },
        db={"creature_template": {"entry": 9140014}},
        mount_type="水上坐骑",
    )
    fields = (
        next(p for p in build_dbc_plan(mount).plans if p.dbc_file == "Spell.dbc")
        .operations[0]
        .fields
    )
    assert fields.get("Effect_3") != 6
    assert fields["EffectAura_2"] == 58
    assert fields.get("EffectAura_3") != 104


def _patch_spell_record(
    monkeypatch: pytest.MonkeyPatch,
    spell_id: int,
    record: dict[str, Any] | None,
    extra: dict[tuple[str, int], dict[str, Any]] | None = None,
) -> None:
    """把 app.patches.mount_builder 的 DBC 记录查询指向给定桩记录（其余返回 None）。"""
    stubs: dict[tuple[str, int], dict[str, Any]] = {("Spell.dbc", spell_id): record}
    stubs.update(extra or {})

    def _fake(dbc_path: Path, record_id: int | None) -> dict[str, Any] | None:
        return stubs.get((dbc_path.name, record_id or 0))

    monkeypatch.setattr(_validation, "record_by_id", _fake)
    monkeypatch.setattr(_feature_checks, "record_by_id", _fake)


@_requires_dbc_source
def test_validate_job_feature_effects_pass(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """标签与构建后法术记录一致时，水面/水下校验通过（双标签走水上模板）。"""
    sample_mount.mount_type = "水上坐骑"
    sample_mount.special_features = ["水面行走", "水下骑乘"]
    sample_mount.dbc.spell.swim_speed = 100
    _patch_spell_record(
        monkeypatch,
        80000,
        {
            "EffectAura_2": 58,
            "EffectBasePoints_2": 99,
            "Effect_3": 6,
            "EffectAura_3": 104,
            "EffectBasePoints_3": -1,
        },
    )

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    by_name = {c.name: c for c in result.checks}
    assert by_name["spell_water_walk_effect_matches_special_features"].passed is True
    assert by_name["spell_swim_effect_matches_special_features"].passed is True


@_requires_dbc_source
def test_validate_job_feature_effects_tagged_missing_fails(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """标签存在但构建后法术记录缺对应光环：error 级失败（双标签走水上模板）。"""
    sample_mount.mount_type = "水上坐骑"
    sample_mount.special_features = ["水面行走", "水下骑乘"]
    _patch_spell_record(monkeypatch, 80000, {"Effect_3": 6, "EffectAura_3": 32})

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    by_name = {c.name: c for c in result.checks}
    assert by_name["spell_water_walk_effect_matches_special_features"].passed is False
    assert by_name["spell_water_walk_effect_matches_special_features"].severity == "error"
    assert by_name["spell_swim_effect_matches_special_features"].passed is False
    assert by_name["spell_swim_effect_matches_special_features"].severity == "error"


@_requires_dbc_source
def test_validate_job_feature_effects_swim_base_points_mismatch_fails(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """游泳光环存在但 EffectBasePoints 与 swim_speed 不符：校验失败。"""
    sample_mount.special_features = ["水下骑乘"]
    sample_mount.dbc.spell.swim_speed = 100
    _patch_spell_record(
        monkeypatch,
        80000,
        {"Effect_3": 6, "EffectAura_3": 58, "EffectBasePoints_3": 59},
    )

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    by_name = {c.name: c for c in result.checks}
    assert by_name["spell_swim_effect_matches_special_features"].passed is False


@_requires_dbc_source
def test_validate_job_feature_effects_untagged_present_warns(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """未标注却出现对应光环：降级 warning，不阻断整体通过。"""
    _patch_spell_record(
        monkeypatch,
        80000,
        {
            "EffectAura_2": 58,
            "EffectBasePoints_2": 59,
            "Effect_3": 6,
            "EffectAura_3": 104,
            "EffectBasePoints_3": -1,
        },
        extra={
            ("CreatureModelData.dbc", 4000): {
                "ModelName": r"creature\ardenwealdstag\ardenwealdstagmount.m2",
            },
            ("CreatureDisplayInfo.dbc", 140000): {"ModelID": 4000},
        },
    )

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [Path("creature/ardenwealdstag/ardenwealdstagmount.m2")])
    by_name = {c.name: c for c in result.checks}
    ww = by_name["spell_water_walk_effect_matches_special_features"]
    sw = by_name["spell_swim_effect_matches_special_features"]
    assert ww.passed is False
    assert ww.severity == "warning"
    assert sw.passed is False
    assert sw.severity == "warning"
    assert result.passed is True


def test_build_sql_plan_structure(sample_mount: Mount) -> None:
    """验证 sql-plan 结构。"""
    plan = build_sql_plan(sample_mount)

    assert plan.target_database == "acore_world"
    assert plan.output_sql_file == "output/db_patch.sql"

    table_names = {t.name for t in plan.tables}
    assert table_names == {
        "creature_model_info",
        "creature_template",
        "creature_template_model",
        "item_template",
    }


def test_build_sql_plan_dispatch_by_type() -> None:
    """显式分派按类型：npc 无生成器抛 ValueError；item 只出 item_template 与掉落表。"""
    with pytest.raises(ValueError, match="npc"):
        build_sql_plan(make_npc(1))

    plan = build_sql_plan(make_item(1, drop={"entry": 1853, "rate": 0.01}))
    assert [table.name for table in plan.tables] == ["item_template", "creature_loot_template"]
    assert plan.tables[1].records[0]["Chance"] == 1.0


def test_build_sql_plan_creature_template_model(sample_mount: Mount) -> None:
    """creature_template_model 关联 creature_template.entry 与 creature_display_info.id。"""
    plan = build_sql_plan(sample_mount)
    ctm_table = next(t for t in plan.tables if t.name == "creature_template_model")
    record = ctm_table.records[0]

    assert record["CreatureID"] == 9140000
    assert record["CreatureDisplayID"] == 140000
    assert record["Idx"] == 0
    assert record["DisplayScale"] == 1.0
    assert record["Probability"] == 1.0
    assert record["VerifiedBuild"] == 0


def test_build_sql_plan_mount_spell_defaults(sample_mount: Mount) -> None:
    """坐骑物品 spellid_1=55884、spelltrigger_2=6 等 mount 默认值被强制填充。"""
    plan = build_sql_plan(sample_mount)
    item_table = next(t for t in plan.tables if t.name == "item_template")
    record = item_table.records[0]

    assert record["spellid_1"] == 55884
    assert record["spelltrigger_2"] == 6
    assert record["spellcharges_1"] == -1
    assert record["spellcooldown_1"] == -1
    assert record["spellcategory_1"] == 330
    assert record["spellcategorycooldown_1"] == 3000
    assert record["spellcooldown_2"] == -1
    assert record["spellcategorycooldown_2"] == -1


def test_build_sql_plan_creature_template_batch1_fields(sample_mount: Mount) -> None:
    """creature_template 输出包含 batch1 写入的所有非默认字段。"""
    plan = build_sql_plan(sample_mount)
    ct_table = next(t for t in plan.tables if t.name == "creature_template")
    record = ct_table.records[0]

    assert record["entry"] == 9140000
    assert record["name"] == "测试符文牡鹿"
    assert record["faction"] == 35
    assert record["type"] == 1
    assert record["unit_class"] == 1
    assert record["unit_flags2"] == 2048
    # 新增的 batch1 默认字段
    assert record["minlevel"] == 1
    assert record["maxlevel"] == 2
    assert record["speed_walk"] == 1.0
    assert record["speed_run"] == 1.14286
    assert record["speed_swim"] == 1.0
    assert record["speed_flight"] == 1.0
    assert record["detection_range"] == 1.0
    assert record["HoverHeight"] == 1.0
    assert record["DamageModifier"] == 1.0
    assert record["HealthModifier"] == 1.0
    assert record["ManaModifier"] == 1.0
    assert record["ArmorModifier"] == 1.0
    assert record["ExperienceModifier"] == 1.0
    assert record["RegenHealth"] == 1
    assert record["flags_extra"] == 2


def test_build_sql_plan_item_template_batch1_fields(sample_mount: Mount) -> None:
    """item_template 输出包含 batch1 写入的所有非默认字段。"""
    plan = build_sql_plan(sample_mount)
    item_table = next(t for t in plan.tables if t.name == "item_template")
    record = item_table.records[0]

    assert record["entry"] == 91000
    assert record["class"] == 15
    assert record["subclass"] == 5
    assert record["displayid"] == 95357
    assert record["Quality"] == 4
    assert record["AllowableClass"] == -1
    assert record["AllowableRace"] == 2047
    # 新增的 batch1 默认字段
    assert record["BuyCount"] == 1
    assert record["BuyPrice"] == 1000000
    assert record["SellPrice"] == 250000
    assert record["InventoryType"] == 0
    assert record["ItemLevel"] == 40
    assert record["RequiredLevel"] == 40
    assert record["RequiredSkill"] == 762
    assert record["RequiredSkillRank"] == 150
    assert record["bonding"] == 1
    assert record["Material"] == 4
    assert record["sheath"] == 0
    assert record["stackable"] == 1
    assert record["description"] == " 教你学会召唤这种坐骑。这是一种非常快速的坐骑。"


def test_build_sql_plan_item_template_flags_passthrough(sample_mount: Mount) -> None:
    """item_template.Flags 仅在 YAML 显式设置时输出（传家宝 0x08000000 同账号可邮寄）。"""
    default_plan = build_sql_plan(sample_mount)
    default_record = next(t for t in default_plan.tables if t.name == "item_template").records[0]
    assert "Flags" not in default_record

    sample_mount.db.item_template.Flags = 0x08000000
    plan = build_sql_plan(sample_mount)
    record = next(t for t in plan.tables if t.name == "item_template").records[0]
    assert record["Flags"] == 134217728
    assert record["bonding"] == 1


def test_build_sql_plan_respects_yaml_overrides_for_new_fields(sample_mount: Mount) -> None:
    """YAML 中显式设置的新字段应保留用户值，而非使用默认。"""
    sample_mount.db.creature_template.speed_run = 1.0  # 慢速坐骑
    sample_mount.db.creature_template.flags_extra = 0
    sample_mount.db.item_template.RequiredSkillRank = 75  # 初级骑术
    sample_mount.db.item_template.BuyPrice = 500000

    plan = build_sql_plan(sample_mount)
    ct_record = next(t for t in plan.tables if t.name == "creature_template").records[0]
    it_record = next(t for t in plan.tables if t.name == "item_template").records[0]

    assert ct_record["speed_run"] == 1.0
    assert ct_record["flags_extra"] == 0
    assert it_record["RequiredSkillRank"] == 75
    assert it_record["BuyPrice"] == 500000


def test_build_sql_plan_item_spell_link(sample_mount: Mount) -> None:
    """验证 item_template.spellid_2 链接到 spell.id。"""
    plan = build_sql_plan(sample_mount)
    item_table = next(t for t in plan.tables if t.name == "item_template")
    record = item_table.records[0]

    assert record["spellid_2"] == 80000


def test_build_assets_json(sample_mount: Mount) -> None:
    """验证 assets.json 结构。"""
    assets = build_assets_json(sample_mount)

    assert assets["resource_type"] == "mount"
    assert assets["resource_id"] == 3
    assert assets["model_folder"] == "ardenwealdstagmount_test"
    assert "m2_files" in assets
    assert "blp_files" in assets
    assert "texture_variations" in assets
    # 测试资源目录不存在
    assert assets["exists"] is False


def test_dbc_plan_yaml_roundtrip(sample_mount: Mount, tmp_path: Path) -> None:
    """验证 dbc-plan 可以序列化为 YAML 并反序列化。"""
    plan = build_dbc_plan(sample_mount)
    path = tmp_path / "dbc-plan.yaml"
    with path.open("w", encoding="utf-8") as f:
        yaml.dump(plan.model_dump(exclude_none=False), f, allow_unicode=True, sort_keys=False)

    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    assert data["plans"][0]["dbc_file"] == "CreatureModelData.dbc"
    assert data["plans"][2]["operations"][0]["fields"]["Mechanic"] == 21


# ---------------------------------------------------------------------------
# Loot SQL 生成（DropInfo -> creature_loot_template）
# ---------------------------------------------------------------------------


def test_build_sql_plan_includes_loot_when_drop_entry_present(sample_mount: Mount) -> None:
    """DropInfo.entry 存在时生成 creature_loot_template 表。"""
    sample_mount.drop = DropInfo(entry=1853, instance="通灵学院", boss="黑暗院长加丁", rate=0.01)
    plan = build_sql_plan(sample_mount)

    loot_table = next((t for t in plan.tables if t.name == "creature_loot_template"), None)
    assert loot_table is not None
    record = loot_table.records[0]
    assert record["Entry"] == 1853
    assert record["Item"] == 91000
    # rate=0.01 (1%) 转换为 SQL Chance 字段时乘以 100 → 1.0
    assert record["Chance"] == 1.0
    assert record["MinCount"] == 1
    assert record["MaxCount"] == 1


def test_build_sql_plan_skips_loot_when_drop_entry_missing(sample_mount: Mount) -> None:
    """DropInfo.entry 缺失时不生成 creature_loot_template。"""
    sample_mount.drop = DropInfo()
    plan = build_sql_plan(sample_mount)

    loot_table = next((t for t in plan.tables if t.name == "creature_loot_template"), None)
    assert loot_table is None


def test_build_sql_plan_loot_default_chance_when_rate_missing(sample_mount: Mount) -> None:
    """DropInfo.rate 缺失时使用 100.0 作为默认 Chance。"""
    sample_mount.drop = DropInfo(entry=1853)
    plan = build_sql_plan(sample_mount)

    loot_table = next(t for t in plan.tables if t.name == "creature_loot_template")
    assert loot_table.records[0]["Chance"] == 100.0


def test_build_sql_plan_loot_chance_percent_conversion(sample_mount: Mount) -> None:
    """DropInfo.rate=0.035 (3.5%) 转换为 SQL Chance 字段时为精确的 3.5（无浮点噪声）。"""
    sample_mount.drop = DropInfo(entry=1853, rate=0.035)
    plan = build_sql_plan(sample_mount)

    loot_table = next(t for t in plan.tables if t.name == "creature_loot_template")
    assert loot_table.records[0]["Chance"] == 3.5
    assert repr(loot_table.records[0]["Chance"]) == "3.5"


def test_build_sql_plan_gameobject_drop_uses_gameobject_loot_table(sample_mount: Mount) -> None:
    """DropInfo.source=gameobject 时生成 gameobject_loot_template 而非 creature 表。"""
    sample_mount.drop = DropInfo(
        source="gameobject", entry=21764, instance="英雄地下城", boss="加固的邪铁宝箱", rate=0.02
    )
    plan = build_sql_plan(sample_mount)

    assert next((t for t in plan.tables if t.name == "creature_loot_template"), None) is None
    loot_table = next(t for t in plan.tables if t.name == "gameobject_loot_template")
    record = loot_table.records[0]
    assert record["Entry"] == 21764
    assert record["Item"] == 91000
    assert record["Chance"] == 2.0
    assert record["MinCount"] == 1
    assert record["MaxCount"] == 1


def test_build_sql_plan_unregistered_drop_source_raises(sample_mount: Mount) -> None:
    """掉落来源没登记进 LOOT_TABLE_BY_SOURCE 时报错，不再 else 兜底进 gameobject 表。"""
    sample_mount.drop = DropInfo(entry=1853, rate=0.01).model_copy(update={"source": "npc"})
    with pytest.raises(ValueError, match="npc"):
        build_sql_plan(sample_mount)
    # 导出器会产出的每张掉落表，SQL 生成都必须路由到 loot 文件
    assert set(LOOT_TABLE_BY_SOURCE.values()) <= set(mpb.LOOT_TABLES)


# ---------------------------------------------------------------------------
# generate_sql：单 job 子目录写入
# ---------------------------------------------------------------------------


def _patch_sql_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """把 app.patches.mount_builder 的 SQL 输出目录指向 tmp_path（模块侧与任务侧都隔离）。"""
    sql_link_dir = tmp_path / "sql" / "azerothcore-updates"
    sql_mounts_dir = sql_link_dir / "mounts"
    sql_link_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "sql_updates_link_dir", sql_link_dir)
    monkeypatch.setattr(settings, "sql_mounts_dir", sql_mounts_dir)
    monkeypatch.setattr(_sql, "ensure_sql_symlink", lambda: None)
    monkeypatch.setattr(settings, "patch_jobs_dir", tmp_path / "patch-jobs")
    return sql_link_dir, sql_mounts_dir


def _sql_paths(result: mpb.SqlGenResult) -> list[Path]:
    return [r.path for r in result.results]


def _sql_status(result: mpb.SqlGenResult, path: Path) -> str:
    return next(r.status for r in result.results if r.path == path)


def test_generate_sql_module_output_writes_to_mount_subdir(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """module 输出写模块 mounts/{id:04d}_{slug}/，文件头不带 Job/Date。"""
    _, sql_mounts_dir = _patch_sql_dirs(tmp_path, monkeypatch)

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.generate_sql(ctx, output="module")
    assert result.files == _sql_paths(result)
    add_file = result.files[0]
    assert add_file.parent == sql_mounts_dir / "0003_ardenwealdstagmount_test"
    assert add_file.name == "0003_mount_add.sql"
    assert _sql_status(result, add_file) == "written"

    content = add_file.read_text(encoding="utf-8")
    assert "INSERT INTO `item_template`" in content
    assert "INSERT INTO `creature_template`" in content
    assert "INSERT INTO `creature_model_info`" in content
    assert "-- Job:" not in content
    assert "-- Date:" not in content
    assert "-- Resource ID: 0003" in content


def test_generate_sql_job_output_stays_in_job_dir(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """默认（调试构建）SQL 只落任务目录 sql/，不碰模块目录。"""
    _, sql_mounts_dir = _patch_sql_dirs(tmp_path, monkeypatch)
    sample_mount.drop = DropInfo(entry=1853, instance="通灵学院", boss="黑暗院长加丁", rate=0.01)

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.generate_sql(ctx)

    assert [p.name for p in result.files] == ["0003_mount_add.sql", "0003_mount_loot.sql"]
    assert all(p.parent == job_dir / "sql" for p in result.files)
    assert all(p.exists() for p in result.files)
    assert not sql_mounts_dir.exists() or not any(sql_mounts_dir.iterdir())


def test_generate_sql_is_byte_stable(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """内容不变则字节不变：第二次生成全部 unchanged，不重写文件。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    sample_mount.drop = DropInfo(entry=1853, rate=0.02)

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)
    first = mpb.generate_sql(ctx, output="module")
    snapshots = {p: p.read_bytes() for p in first.files}
    mtimes = {p: p.stat().st_mtime_ns for p in first.files}

    second = mpb.generate_sql(ctx, output="module")

    assert [r.status for r in second.results] == ["unchanged", "unchanged"]
    assert {p: p.read_bytes() for p in second.files} == snapshots
    assert {p: p.stat().st_mtime_ns for p in second.files} == mtimes


def test_generate_sql_custom_item_loot_deletes_by_item(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """自定义物品（≥60000）的掉落对三张 loot 表按 Item 删，挂点变更不遗留旧行。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    sample_mount.drop = DropInfo(entry=1853, instance="通灵学院", boss="黑暗院长加丁", rate=0.01)

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.generate_sql(ctx)
    add_file, loot_file = result.files
    assert add_file.name == "0003_mount_add.sql"
    assert loot_file.name == "0003_mount_loot.sql"

    loot_content = loot_file.read_text(encoding="utf-8")
    assert "INSERT INTO `creature_loot_template`" in loot_content
    for table in ("creature_loot_template", "gameobject_loot_template", "item_loot_template"):
        assert f"DELETE FROM `{table}` WHERE `Item` = 91000;" in loot_content
    assert "`Entry` = 1853 AND `Item` = 91000" not in loot_content
    # 按 Item 的 DELETE 必须出现在 INSERT 之前
    assert loot_content.index("WHERE `Item` = 91000;") < loot_content.index("INSERT INTO")
    # 未开 set_lootid 的款不回填 creature_template.lootid
    assert "lootid" not in loot_content

    add_content = add_file.read_text(encoding="utf-8")
    assert "creature_loot_template" not in add_content


def test_generate_sql_official_item_loot_keeps_entry_item_delete(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """复用官方物品（<60000）保持 (Entry, Item)，不碰官方在其他 Entry 下的行。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    sample_mount.db.item_template.entry = 44151
    sample_mount.drop = DropInfo(entry=1853, rate=0.02)

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    loot_file = mpb.generate_sql(ctx).files[1]
    content = loot_file.read_text(encoding="utf-8")
    assert (
        "DELETE FROM `creature_loot_template` WHERE `Entry` = 1853 AND `Item` = 44151;" in content
    )
    assert "WHERE `Item` = 44151;" not in content
    assert "gameobject_loot_template" not in content


def test_generate_sql_routes_gameobject_loot_to_loot_file(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """source=gameobject 的掉落写入 _mount_loot.sql。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    sample_mount.drop = DropInfo(source="gameobject", entry=21764, rate=0.02)

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.generate_sql(ctx)
    assert len(result.files) == 2
    add_file, loot_file = result.files
    loot_content = loot_file.read_text(encoding="utf-8")
    assert (
        "INSERT INTO `gameobject_loot_template` (`Entry`, `Item`, `Reference`, `Chance`"
        in loot_content
    )
    assert "21764" in loot_content and "91000" in loot_content
    assert "INSERT INTO `creature_loot_template`" not in loot_content

    add_content = add_file.read_text(encoding="utf-8")
    assert "gameobject_loot_template" not in add_content


def test_generate_sql_tombstone_when_drop_removed(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """module 输出：YAML 已无 drop 而旧 loot 文件存在 → 重写为仅含 DELETE 的墓碑。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    sample_mount.drop = DropInfo(entry=1853, rate=0.02)
    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)
    loot_file = mpb.generate_sql(ctx, output="module").files[1]

    sample_mount.drop = DropInfo()
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)
    result = mpb.generate_sql(ctx, output="module")

    assert loot_file in result.files
    assert _sql_status(result, loot_file) == "tombstone"
    tombstone = loot_file.read_text(encoding="utf-8")
    assert "INSERT" not in tombstone
    for table in ("creature_loot_template", "gameobject_loot_template", "item_loot_template"):
        assert f"DELETE FROM `{table}` WHERE `Item` = 91000;" in tombstone
    # 墓碑一旦产生长期保留：再次生成 unchanged
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)
    assert _sql_status(mpb.generate_sql(ctx, output="module"), loot_file) == "unchanged"


def test_tombstone_restores_lootid_backfill(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """set_lootid 的款移除 drop 后：墓碑把 creature_template.lootid 还原为 0，且不再含回填语句。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    sample_mount.drop = DropInfo(entry=1853, rate=0.02, set_lootid=True)
    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)
    loot_file = mpb.generate_sql(ctx, output="module").files[1]

    sample_mount.drop = DropInfo()
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)
    assert _sql_status(mpb.generate_sql(ctx, output="module"), loot_file) == "tombstone"

    tombstone = loot_file.read_text(encoding="utf-8")
    assert (
        "UPDATE `creature_template` SET `lootid` = 0 WHERE `entry` = 1853 AND `lootid` = 1853;"
        in tombstone
    )
    assert "SET `lootid` = `entry`" not in tombstone


def test_tombstone_from_legacy_file_keeps_official_pair_deletes(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """旧格式 loot 文件（含 Date 头与 (Entry, Item) DELETE）→ 墓碑保留旧 DELETE 并按 Item 删。"""
    sql_mounts_dir = _patch_sql_dirs(tmp_path, monkeypatch)[1]
    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)
    legacy = (
        "-- ============================================================\n"
        "-- mod-custom-content: 坐骑掉落：测试符文牡鹿\n"
        "-- Date: 2024-01-01\n"
        "-- ============================================================\n"
        "\n"
        "DELETE FROM `creature_loot_template` WHERE `Entry` = 1853 AND `Item` = 91000;\n"
        "INSERT INTO `creature_loot_template` (`Entry`, `Item`, `Chance`)\n"
        "VALUES (1853, 91000, 1.0);\n"
        "\n"
        "DELETE FROM `creature_loot_template` WHERE `Entry` = 1853 AND `Item` = 33977;\n"
        "INSERT INTO `creature_loot_template` (`Entry`, `Item`, `Chance`)\n"
        "VALUES (1853, 33977, 1.0);\n"
    )
    loot_file = sql_mounts_dir / "0003_ardenwealdstagmount_test" / "0003_mount_loot.sql"
    loot_file.parent.mkdir(parents=True)
    loot_file.write_text(legacy, encoding="utf-8")

    result = mpb.generate_sql(ctx, output="module")

    assert _sql_status(result, loot_file) == "tombstone"
    content = loot_file.read_text(encoding="utf-8")
    assert "-- Date:" not in content
    assert "INSERT" not in content
    assert (
        content.count(
            "DELETE FROM `creature_loot_template` WHERE `Entry` = 1853 AND `Item` = 91000;"
        )
        == 1
    )
    assert (
        "DELETE FROM `creature_loot_template` WHERE `Entry` = 1853 AND `Item` = 33977;" in content
    )
    assert content.count("WHERE `Item` = 91000;") == 3
    assert "WHERE `Item` = 33977;" not in content


def test_generate_sql_dry_run_reports_status_without_writing(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """dry_run 只比对：new/changed/unchanged，不落盘。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    sample_mount.drop = DropInfo(entry=1853, rate=0.02)
    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    planned = mpb.generate_sql(ctx, output="module", dry_run=True)
    assert [p.name for p in planned.files] == ["0003_mount_add.sql", "0003_mount_loot.sql"]
    assert [r.status for r in planned.results] == ["new", "new"]
    assert all(not p.exists() for p in planned.files)

    mpb.generate_sql(ctx, output="module")
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)
    assert [r.status for r in mpb.generate_sql(ctx, output="module", dry_run=True).results] == [
        "unchanged",
        "unchanged",
    ]

    sample_mount.drop.rate = 0.05
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)
    assert [r.status for r in mpb.generate_sql(ctx, output="module", dry_run=True).results] == [
        "unchanged",
        "changed",
    ]


# ---------------------------------------------------------------------------
# JobContext：现场读取真相源（重构核心价值回归测试）
# ---------------------------------------------------------------------------


def test_build_job_context_reads_latest_values(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """资源变更后重新构建上下文，计划应反映最新值（无快照滞留）。"""
    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx1 = make_job_context(job_dir, sample_mount, monkeypatch)
    assert mpb.job_item_entry(ctx1) == 91000

    sample_mount.db.item_template.entry = 91999
    monkeypatch.setattr("app.resources.store.load_resource", lambda t, i: sample_mount)
    ctx2 = mpb.build_job_context(job_dir)
    assert mpb.job_item_entry(ctx2) == 91999


def test_build_job_context_missing_resource_raises(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """job.json 引用的资源不存在时抛出 MountPatchBuilderError。"""
    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    write_resource_job(job_dir, sample_mount)
    monkeypatch.setattr("app.resources.store.load_resource", lambda t, i: None)

    with pytest.raises(mpb.MountPatchBuilderError):
        mpb.build_job_context(job_dir)


def test_dry_run_dumps_plans(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """dry-run 把计划写入任务目录 plans/，清理函数可移除遗留 plans/。"""
    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    mpb.dump_plans([ctx])
    plans_dir = job_dir / "plans"
    assert (plans_dir / "dbc-plan.yaml").exists()
    assert (plans_dir / "sql-plan.yaml").exists()
    assert (plans_dir / "assets.json").exists()

    mpb.clear_plans([ctx])
    assert not plans_dir.exists()


@_requires_dbc_source
def test_apply_dbc_operations_force_rewrites_existing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """force=True 时已存在记录按计划重写；默认跳过保护历史数据。"""
    import shutil as sh

    from wow_dbc_tool import DBCFile

    dbc_dir = tmp_path / "dbc"
    dbc_dir.mkdir()
    sh.copy2(settings.wow_dbc_dir / "CreatureModelData.dbc", dbc_dir / "CreatureModelData.dbc")
    monkeypatch.setattr(settings, "wow_dbc_dir", dbc_dir)

    fields: dict[str, Any] = {
        "ID": 499999,
        "Flags": 2,
        "ModelName": r"creature\test\force_check.m2",
        "ModelScale": 1.0,
        "BloodID": 1,
        "CollisionWidth": 0.6111,
        "CollisionHeight": 2.031,
        "MountHeight": 0.0,
        "AttachedEffectScale": 1.0,
    }

    def _ops(blood_id: int) -> dict[str, list[tuple[None, dict[str, Any]]]]:
        return {
            "CreatureModelData.dbc": [
                (
                    None,
                    {
                        "action": "add",
                        "record_id": 499999,
                        "fields": {**fields, "BloodID": blood_id},
                    },
                )
            ]
        }

    def _blood_id() -> int | None:
        dbc = DBCFile(dbc_dir / "CreatureModelData.dbc")
        dbc.load()
        rec = dbc.get(ID=499999)
        return rec.to_dict()["BloodID"] if rec else None

    mpb.apply_dbc_operations(_ops(1))
    assert _blood_id() == 1
    # 默认：已存在记录跳过，值不被覆盖
    mpb.apply_dbc_operations(_ops(3))
    assert _blood_id() == 1
    # force：已存在记录按计划重写
    mpb.apply_dbc_operations(_ops(3), force=True)
    assert _blood_id() == 3


@_requires_dbc_source
def test_apply_dbc_operations_captures_audit_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """apply_dbc_operations 返回字段级审计记录（before→after 与 action_taken）。"""
    import shutil as sh

    dbc_dir = tmp_path / "dbc"
    dbc_dir.mkdir()
    sh.copy2(settings.wow_dbc_dir / "CreatureModelData.dbc", dbc_dir / "CreatureModelData.dbc")
    monkeypatch.setattr(settings, "wow_dbc_dir", dbc_dir)

    fields: dict[str, Any] = {
        "ID": 499998,
        "Flags": 2,
        "ModelName": r"creature\test\audit_check.m2",
        "ModelScale": 1.0,
        "BloodID": 7,
        "CollisionWidth": 0.6111,
        "CollisionHeight": 2.031,
        "MountHeight": 0.0,
        "AttachedEffectScale": 1.0,
    }

    def _ops(blood_id: int) -> dict[str, list[tuple[None, dict[str, Any]]]]:
        return {
            "CreatureModelData.dbc": [
                (
                    None,
                    {
                        "action": "add",
                        "record_id": 499998,
                        "fields": {**fields, "BloodID": blood_id},
                    },
                )
            ]
        }

    # 新增记录：before 为 None
    records = mpb.apply_dbc_operations(_ops(7))
    assert len(records) == 1
    added = records[0]
    assert added["dbc_file"] == "CreatureModelData.dbc"
    assert added["record_id"] == 499998
    assert added["action_taken"] == "added"
    assert added["before"] is None
    assert added["after"]["BloodID"] == 7

    # 已存在默认跳过：before 捕获旧值
    records = mpb.apply_dbc_operations(_ops(9))
    skipped = records[0]
    assert skipped["action_taken"] == "skipped_existing"
    assert skipped["before"]["BloodID"] == 7
    assert skipped["after"]["BloodID"] == 9

    # force 重写：edited，before 仍为旧值
    records = mpb.apply_dbc_operations(_ops(9), force=True)
    edited = records[0]
    assert edited["action_taken"] == "edited"
    assert edited["before"]["BloodID"] == 7
    assert edited["after"]["BloodID"] == 9


@_requires_dbc_source
def test_apply_dbc_operations_sorts_records_by_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """写出的 DBC 按 ID 升序排列，保证客户端二分查找可达。"""
    import shutil as sh

    from wow_dbc_tool import DBCFile

    dbc_dir = tmp_path / "dbc"
    dbc_dir.mkdir()
    sh.copy2(settings.wow_dbc_dir / "CreatureModelData.dbc", dbc_dir / "CreatureModelData.dbc")
    monkeypatch.setattr(settings, "wow_dbc_dir", dbc_dir)

    def _ops(record_id: int) -> dict[str, list[tuple[None, dict[str, Any]]]]:
        return {
            "CreatureModelData.dbc": [
                (
                    None,
                    {
                        "action": "add",
                        "record_id": record_id,
                        "fields": {
                            "ID": record_id,
                            "Flags": 2,
                            "ModelName": rf"creature\test\sort_{record_id}.m2",
                            "ModelScale": 1.0,
                            "BloodID": 1,
                            "CollisionWidth": 0.6111,
                            "CollisionHeight": 2.031,
                            "MountHeight": 0.0,
                            "AttachedEffectScale": 1.0,
                        },
                    },
                )
            ]
        }

    mpb.apply_dbc_operations(_ops(499997))
    mpb.apply_dbc_operations(_ops(499996))

    dbc = DBCFile(dbc_dir / "CreatureModelData.dbc")
    dbc.load()
    ids = [int(record.get("ID")) for record in dbc.records]
    assert ids == sorted(ids)
    assert 499996 in ids and 499997 in ids

    # 新增行按 ID 落到正确位置，而不是追加到文件末尾。
    assert ids.index(499996) < ids.index(499997)
    assert ids.index(499996) < len(ids) - 1


def test_validate_job_checks_creature_template_model_link(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """显示信息校验基于 creature_template_model 关联（AC 已无 modelid1 列）。"""
    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])

    names = [c.name for c in result.checks]
    assert "creature_display_info_id_matches_creature_template_model" in names
    assert "creature_display_info_id_matches_creature_template_modelid1" not in names
    check = next(
        c
        for c in result.checks
        if c.name == "creature_display_info_id_matches_creature_template_model"
    )
    assert check.passed is True
    assert check.expected == {"CreatureID": 9140000, "CreatureDisplayID": 140000}


# ---------------------------------------------------------------------------
# 多人骑乘：vehicle 配置块 → DBC/SQL 计划与校验
# ---------------------------------------------------------------------------


def _make_vehicle_mount(sample_mount: Mount, **vehicle_kwargs: Any) -> Mount:
    """给样本坐骑挂载 vehicle 配置（默认双人自建载具）。"""
    sample_mount.vehicle = VehicleConfig(**vehicle_kwargs)
    return sample_mount


def test_vehicle_config_requires_seat_ids_for_custom_id() -> None:
    """自建 Vehicle.dbc 记录必须声明乘客座位。"""
    with pytest.raises(ValidationError, match="seat_ids"):
        VehicleConfig(vehicle_id=90000)
    with pytest.raises(ValidationError, match="seat_ids"):
        VehicleConfig(vehicle_id=90000, seat_ids=list(range(9)))
    # 复用官方多座载具时 seat_ids 可省略
    config = VehicleConfig(vehicle_id=312)
    assert config.seat_ids == []
    # accessory seat_id 超界
    with pytest.raises(ValidationError):
        VehicleAccessory(accessory_entry=30000, seat_id=8)


def test_build_dbc_plan_custom_vehicle(sample_mount: Mount) -> None:
    """双人自建：生成 Vehicle.dbc add 计划，SeatID 槽位从 1 起枚举。"""
    mount = _make_vehicle_mount(sample_mount, vehicle_id=90000, seat_ids=[2764])
    plan = build_dbc_plan(mount)

    vehicle_files = [p for p in plan.plans if p.dbc_file == "Vehicle.dbc"]
    assert len(vehicle_files) == 1
    op = vehicle_files[0].operations[0]
    assert op.action == "add"
    assert op.record_id == 90000
    assert op.fields["ID"] == 90000
    assert op.fields["SeatID_1"] == 2764
    assert "SeatID_2" not in op.fields
    assert op.fields["Flags"] == 1073741824
    assert op.fields["VehicleUIIndicatorID"] == 225


def test_build_dbc_plan_official_vehicle_no_dbc_change(sample_mount: Mount) -> None:
    """三人复用官方 312：零 DBC 改动。"""
    mount = _make_vehicle_mount(sample_mount, vehicle_id=312)
    plan = build_dbc_plan(mount)
    assert all(p.dbc_file != "Vehicle.dbc" for p in plan.plans)


def test_build_dbc_plan_no_vehicle_regression(sample_mount: Mount) -> None:
    """无 vehicle 配置时不生成 Vehicle.dbc 计划（回归）。"""
    plan = build_dbc_plan(sample_mount)
    assert all(p.dbc_file != "Vehicle.dbc" for p in plan.plans)
    sql_plan = build_sql_plan(sample_mount)
    table_names = [t.name for t in sql_plan.tables]
    assert "npc_spellclick_spells" not in table_names
    assert "vehicle_template_accessory" not in table_names


def test_build_sql_plan_vehicle_tables(sample_mount: Mount) -> None:
    """vehicle 配置生成三表内容：VehicleId 注入 + spellclick + accessory，顺序正确。"""
    mount = _make_vehicle_mount(
        sample_mount,
        vehicle_id=90000,
        seat_ids=[2764],
        accessories=[
            VehicleAccessory(accessory_entry=30001, seat_id=0),
            VehicleAccessory(accessory_entry=30002, seat_id=1, minion=1),
        ],
    )
    sql_plan = build_sql_plan(mount)
    tables = {t.name: t for t in sql_plan.tables}

    ct_record = tables["creature_template"].records[0]
    assert ct_record["VehicleId"] == 90000

    sc_record = tables["npc_spellclick_spells"].records[0]
    assert sc_record == {
        "npc_entry": 9140000,
        "spell_id": 46598,
        "cast_flags": 1,
        "user_type": 0,
    }

    acc_records = tables["vehicle_template_accessory"].records
    assert len(acc_records) == 2
    assert acc_records[0]["entry"] == 9140000
    assert acc_records[0]["accessory_entry"] == 30001
    assert acc_records[0]["seat_id"] == 0
    assert acc_records[0]["summontype"] == 6
    assert acc_records[1]["minion"] == 1

    # 服务端先加载 npc_spellclick_spells 再加载 vehicle_template_accessory
    names = [t.name for t in sql_plan.tables]
    assert names.index("npc_spellclick_spells") < names.index("vehicle_template_accessory")


def test_build_sql_plan_official_vehicle_injects_vehicle_id(sample_mount: Mount) -> None:
    """复用官方 312 时仅注入 VehicleId 与 spellclick，无 accessory 表。"""
    mount = _make_vehicle_mount(sample_mount, vehicle_id=312)
    sql_plan = build_sql_plan(mount)
    tables = {t.name: t for t in sql_plan.tables}
    assert tables["creature_template"].records[0]["VehicleId"] == 312
    assert "npc_spellclick_spells" in tables
    assert "vehicle_template_accessory" not in tables


def test_delete_where_clause_vehicle_tables() -> None:
    """vehicle 两表 DELETE 使用复合主键，避免重复 INSERT。"""
    sc_clause = mpb.build_delete_where_clause(
        "npc_spellclick_spells", {"npc_entry": 9140000, "spell_id": 46598}
    )
    assert sc_clause == "`npc_entry` = 9140000 AND `spell_id` = 46598"

    # AC 主键为 (entry, seat_id)
    acc_clause = mpb.build_delete_where_clause(
        "vehicle_template_accessory",
        {"entry": 9140000, "accessory_entry": 30001, "seat_id": 0},
    )
    assert acc_clause == "`entry` = 9140000 AND `seat_id` = 0"

    # 键缺失时返回 None（不生成 DELETE）
    assert mpb.build_delete_where_clause("npc_spellclick_spells", {"npc_entry": 1}) is None


def test_delete_where_clause_unregistered_table_raises() -> None:
    """未登记主键列的表直接报错，不再静默按 `ID` 删（漏 DELETE → 重放撞主键）。"""
    assert (
        mpb.build_delete_where_clause("creature_model_info", {"DisplayID": 123})
        == "`DisplayID` = 123"
    )
    assert mpb.build_delete_where_clause("creature_template", {"entry": 5}) == "`entry` = 5"
    assert mpb.build_delete_where_clause("item_template", {"entry": 5}) == "`entry` = 5"
    with pytest.raises(mpb.MountPatchBuilderError, match="some_new_table"):
        mpb.build_delete_where_clause("some_new_table", {"ID": 1, "Foo": 2})


def test_generate_sql_writes_vehicle_tables(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """端到端 SQL 文件包含 vehicle 三表及复合键 DELETE。"""
    _patch_sql_dirs(tmp_path, monkeypatch)
    _make_vehicle_mount(
        sample_mount,
        vehicle_id=90000,
        seat_ids=[2764],
        accessories=[VehicleAccessory(accessory_entry=30001, seat_id=0)],
    )

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.generate_sql(ctx)
    assert len(result.files) == 1
    content = result.files[0].read_text(encoding="utf-8")
    assert (
        "DELETE FROM `npc_spellclick_spells` WHERE `npc_entry` = 9140000 AND `spell_id` = 46598;"
        in content
    )
    assert "INSERT INTO `npc_spellclick_spells`" in content
    assert (
        "DELETE FROM `vehicle_template_accessory` WHERE `entry` = 9140000 AND `seat_id` = 0;"
        in content
    )
    assert "INSERT INTO `vehicle_template_accessory`" in content
    assert "`VehicleId`" in content


@_requires_dbc_source
def test_validate_job_vehicle_official_pass(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """复用官方 312 + 三人骑乘标签：vehicle 相关校验全部通过。"""
    sample_mount.special_features = ["三人骑乘"]
    _make_vehicle_mount(sample_mount, vehicle_id=312)

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    vehicle_checks = {
        c.name: c for c in result.checks if "vehicle" in c.name or "spellclick" in c.name
    }
    assert vehicle_checks["vehicle_id_matches_creature_template_sql"].passed
    assert vehicle_checks["vehicle_dbc_record_matches_plan"].passed
    assert vehicle_checks["vehicle_seat_count_matches_special_features"].passed
    assert vehicle_checks["spellclick_spell_exists"].passed
    assert vehicle_checks["npc_spellclick_sql_present"].passed


@_requires_dbc_source
def test_validate_job_vehicle_custom_missing_dbc_record_fails(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """自建载具记录尚未写入 DBC 时 vehicle_dbc_record_matches_plan 失败。"""
    sample_mount.special_features = ["双人骑乘"]
    # 用一个本地 DBC 里不存在的号段——90000 可能已被历史构建写进源 DBC，
    # 用它会让「记录缺失」这个前提失效。
    _make_vehicle_mount(sample_mount, vehicle_id=90099, seat_ids=[2764])

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    by_name = {c.name: c for c in result.checks}
    assert by_name["vehicle_dbc_record_matches_plan"].passed is False
    assert by_name["vehicle_id_matches_creature_template_sql"].passed is True


@_requires_dbc_source
def test_validate_job_vehicle_seat_count_mismatch_fails(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """双人标签配 2 座自建载具时座位数校验失败；无标签时降级 warning。"""
    sample_mount.special_features = ["双人骑乘"]
    _make_vehicle_mount(sample_mount, vehicle_id=90000, seat_ids=[2764, 2765])

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    by_name = {c.name: c for c in result.checks}
    seat_check = by_name["vehicle_seat_count_matches_special_features"]
    assert seat_check.passed is False
    assert seat_check.severity == "error"

    # 无标签：降级 warning，不影响整体通过
    sample_mount.special_features = []
    ctx2 = make_job_context(job_dir, sample_mount, monkeypatch)
    result2 = mpb.validate_job(ctx2, [])
    by_name2 = {c.name: c for c in result2.checks}
    assert by_name2["vehicle_seat_count_matches_special_features"].severity == "warning"


@_requires_dbc_source
def test_validate_job_vehicle_accessory_seat_out_of_range_fails(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """挂件座位指向 Vehicle.dbc 零值槽位时校验失败。"""
    sample_mount.special_features = ["三人骑乘"]
    # 官方 312 乘客槽位在 SeatID_2/3（0 起 1/2），seat_id=0 指向 SeatID_1=0
    _make_vehicle_mount(
        sample_mount,
        vehicle_id=312,
        accessories=[VehicleAccessory(accessory_entry=30001, seat_id=0)],
    )

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    by_name = {c.name: c for c in result.checks}
    assert by_name["vehicle_accessory_seat_in_range_30001"].passed is False


@_requires_dbc_source
def test_validate_job_accessory_vendor_auctioneer_pass(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """雷龙式配置：商人+拍卖行标签配官方商贩/中立拍卖师挂件，校验通过。"""
    sample_mount.special_features = ["三人骑乘", "自带商人", "自带拍卖行"]
    _make_vehicle_mount(
        sample_mount,
        vehicle_id=312,
        accessories=[
            VehicleAccessory(accessory_entry=32638, seat_id=1),
            VehicleAccessory(accessory_entry=8661, seat_id=2),
        ],
    )

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    by_name = {c.name: c for c in result.checks}
    assert by_name["accessory_vendor_matches_special_features"].passed is True
    assert by_name["accessory_auctioneer_matches_special_features"].passed is True
    # 未标注修理且未挂修理商：修理校验通过
    assert by_name["accessory_repair_matches_special_features"].passed is True


@_requires_dbc_source
def test_validate_job_accessory_repair_pass(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """旅行牛式配置：修理标签配材料/修理商挂件（32639），校验通过。"""
    sample_mount.special_features = ["三人骑乘", "自带商人", "修理"]
    _make_vehicle_mount(
        sample_mount,
        vehicle_id=312,
        accessories=[
            VehicleAccessory(accessory_entry=32638, seat_id=1),
            VehicleAccessory(accessory_entry=32639, seat_id=2),
        ],
    )

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    by_name = {c.name: c for c in result.checks}
    assert by_name["accessory_vendor_matches_special_features"].passed is True
    assert by_name["accessory_repair_matches_special_features"].passed is True


@_requires_dbc_source
def test_validate_job_accessory_tagged_missing_fails(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """标签存在但未挂对应挂件：error 级失败（含完全未挂与挂错能力两种）。"""
    sample_mount.special_features = ["自带商人", "自带拍卖行", "修理"]
    _make_vehicle_mount(sample_mount, vehicle_id=312)

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    by_name = {c.name: c for c in result.checks}
    for name in (
        "accessory_vendor_matches_special_features",
        "accessory_repair_matches_special_features",
        "accessory_auctioneer_matches_special_features",
    ):
        assert by_name[name].passed is False
        assert by_name[name].severity == "error"


@_requires_dbc_source
def test_validate_job_accessory_tagged_no_vehicle_fails(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """标签存在但无任何载具配置：挂件校验 error 级失败。"""
    sample_mount.special_features = ["自带商人", "自带拍卖行"]

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    by_name = {c.name: c for c in result.checks}
    assert by_name["accessory_vendor_matches_special_features"].passed is False
    assert by_name["accessory_vendor_matches_special_features"].severity == "error"
    assert by_name["accessory_auctioneer_matches_special_features"].passed is False


@_requires_dbc_source
def test_validate_job_accessory_untagged_warns(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """未标注商人/拍卖行却挂官方挂件：降级 warning，不阻断整体通过。"""
    _make_vehicle_mount(
        sample_mount,
        vehicle_id=312,
        accessories=[
            VehicleAccessory(accessory_entry=32638, seat_id=1),
            VehicleAccessory(accessory_entry=32639, seat_id=2),
        ],
    )
    _patch_spell_record(
        monkeypatch,
        80000,
        None,
        extra={
            ("CreatureModelData.dbc", 4000): {
                "ModelName": r"creature\ardenwealdstag\ardenwealdstagmount.m2",
            },
            ("CreatureDisplayInfo.dbc", 140000): {"ModelID": 4000},
            ("Vehicle.dbc", 312): {"SeatID_2": 2764, "SeatID_3": 2765},
            ("Spell.dbc", 46598): {"ID": 46598},
        },
    )

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [Path("creature/ardenwealdstag/ardenwealdstagmount.m2")])
    by_name = {c.name: c for c in result.checks}
    vendor = by_name["accessory_vendor_matches_special_features"]
    repair = by_name["accessory_repair_matches_special_features"]
    assert vendor.passed is False
    assert vendor.severity == "warning"
    assert repair.passed is False
    assert repair.severity == "warning"
    assert result.passed is True


@_requires_dbc_source
def test_next_free_id_vehicle() -> None:
    """next_free_id 跳过 DBC 已占用 ID 与 YAML 预留 ID。"""
    # 312 被官方占用，结果必须大于 312
    free = query.next_free_id("Vehicle", 312)
    assert free > 312
    # 明显空闲的起点直接返回
    assert query.next_free_id("Vehicle", 999999) == 999999
    # reserved 合并占用
    assert query.next_free_id("Vehicle", 999999, reserved={999999, 1000000}) == 1000001
    # 缺文件报错
    with pytest.raises(FileNotFoundError):
        query.next_free_id("NoSuchFile", 1)


@_requires_dbc_source
def test_validate_job_zero_ref_field_fails(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """YAML 缺 icon_id → 计划将写 SpellIconID=0 → 零值校验失败（除零雷区）。"""
    sample_mount.dbc.spell.icon_id = None
    # 桩掉所有 DBC 记录查询：Spell #80000 不存在 → 构建时不会跳过该写入
    _patch_spell_record(monkeypatch, 80000, None)

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    zero_checks = [c for c in result.checks if c.name == "dbc_zero_ref_field"]
    assert zero_checks, "缺少 SpellIconID 零值校验项"
    assert all(c.passed is False for c in zero_checks)
    assert result.passed is False


@_requires_dbc_source
def test_validate_job_zero_ref_skipped_when_record_exists(
    sample_mount: Mount,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """记录已存在时构建跳过写入，零值校验不误报。"""
    sample_mount.dbc.spell.icon_id = None
    _patch_spell_record(
        monkeypatch,
        80000,
        {"ID": 80000, "SpellIconID": 14357},
    )

    job_dir = tmp_path / "patch-jobs" / "mount_0003"
    ctx = make_job_context(job_dir, sample_mount, monkeypatch)

    result = mpb.validate_job(ctx, [])
    assert not [c for c in result.checks if c.name == "dbc_zero_ref_field"]
