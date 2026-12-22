"""变装资源的 schema、关联校验、必填字段、更新服务、任务与阵容单元测试。"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.patches import lineup
from app.patches.exporter import create_patch_job, get_patch_job
from app.resources import repository as repo
from app.resources import update as update_svc
from app.resources.costume_validation import check_costume_relationships
from app.resources.repository import resource_slug
from app.resources.store import load_resource
from app.resources.validation import compute_required_fields, relationship_checks_to_out
from app.schemas.resource import AddedStatus, Costume, DebugStatus, Resource
from tests.factories import make_costume, write_resource
from tests.unit.test_resource_update import _update


def _statuses(resource: Resource) -> dict[str, str]:
    """关联校验结果按规则 key 映射为 status。"""
    return {check.rule.key: check.status for check in check_costume_relationships(resource)}


def test_costume_params_required_and_type_vocabulary() -> None:
    """costume 参数块必填；costume_type 只接受受控词表。"""
    with pytest.raises(ValidationError):
        Costume.model_validate({"id": 1})
    assert make_costume(1, costume_type="人物").costume_type == "人物"
    with pytest.raises(ValidationError, match="未知 costume_type"):
        make_costume(1, costume_type="坐骑")


def test_slug_pattern_and_short_name_precedence() -> None:
    """slug 只接受 ASCII 小写短名；短名优先级 slug → model_folder → 目标名 → 编号。"""
    with pytest.raises(ValidationError):
        make_costume(1, slug="Abomination")
    with pytest.raises(ValidationError):
        make_costume(1, slug="-orb")

    assert resource_slug(make_costume(1, slug="abomination")) == "abomination"
    both = make_costume(1, slug="abomination", model_folder="dir")
    assert resource_slug(both) == "abomination"
    assert resource_slug(make_costume(2, model_folder="dir")) == "dir"
    assert resource_slug(make_costume(3)) == "变装3"
    assert resource_slug(make_costume(4, official_db={"name": None})) == "costume0004"


def test_npcs_asset_root_requires_model_folder() -> None:
    """asset_root=npcs 复用 NPC 模型库时必须给 model_folder；原生款 has_model 为假。"""
    with pytest.raises(ValidationError, match="npcs 必须同时填写 model_folder"):
        make_costume(1, asset_root="npcs")
    assert make_costume(1).has_model is False
    custom = make_costume(1, model_folder="lichking", asset_root="npcs")
    assert custom.has_model is True
    assert custom.asset_root == "npcs"


def test_relationship_checks_pass_native_and_custom() -> None:
    """默认夹具的原生款与自定义模型款全部关联规则为 ok。"""
    assert _statuses(make_costume(1)) == {
        "entry_formula": "ok",
        "display_icon": "ok",
        "item_spec": "ok",
        "item_quality": "ok",
    }
    custom = _statuses(make_costume(1, model_folder="lichking"))
    assert set(custom) == {
        "entry_formula",
        "display_icon",
        "costume_display",
        "cmd_formula",
        "model_display",
        "item_spec",
        "item_quality",
    }
    assert set(custom.values()) == {"ok"}


def test_relationship_entry_formula_and_item_spec_mismatch() -> None:
    """物品 entry / 物品口径固定值 / 图标行任一不符即报 mismatch。"""
    entry_mismatch = make_costume(1)
    entry_mismatch.db.item_template.entry = 97002
    assert _statuses(entry_mismatch)["entry_formula"] == "mismatch"

    spec_mismatch = make_costume(1)
    spec_mismatch.db.item_template.spellcooldown_1 = 300000
    assert _statuses(spec_mismatch)["item_spec"] == "mismatch"

    icon_mismatch = make_costume(1)
    icon_mismatch.db.item_template.displayid = 6506
    assert _statuses(icon_mismatch)["display_icon"] == "mismatch"


def test_relationship_item_quality_allowed_values() -> None:
    """物品品质允许 3（蓝）或 4（紫），其余取值报 mismatch，缺省报 missing。"""
    purple = make_costume(1)
    purple.db.item_template.Quality = 4
    assert _statuses(purple)["item_quality"] == "ok"

    invalid = make_costume(1)
    invalid.db.item_template.Quality = 5
    assert _statuses(invalid)["item_quality"] == "mismatch"

    missing = make_costume(1)
    missing.db.item_template.Quality = None
    assert _statuses(missing)["item_quality"] == "missing"


def test_relationship_reserved_id_and_custom_model_chain() -> None:
    """id 3 预留报 mismatch；自定义模型的 CMD/CDI 公式与指向链逐项校验。"""
    assert _statuses(make_costume(3))["reserved_id"] == "mismatch"

    cmd_mismatch = make_costume(1, model_folder="lichking")
    cmd_mismatch.dbc.creature_model_data.id = 120009
    statuses = _statuses(cmd_mismatch)
    assert statuses["cmd_formula"] == "mismatch"
    assert statuses["model_display"] == "mismatch"
    assert statuses["costume_display"] == "ok"

    model_mismatch = make_costume(1, model_folder="lichking")
    model_mismatch.dbc.creature_display_info.model_id = 120009
    statuses = _statuses(model_mismatch)
    assert statuses["model_display"] == "mismatch"
    assert statuses["cmd_formula"] == "ok"


def test_relationship_rules_serialize_mode_and_expected() -> None:
    """响应保留 rule.mode 与字段 expected，单字段 expected 规则也可独立呈现。"""
    checks = check_costume_relationships(make_costume(1, model_folder="lichking"))
    out = {item.rule.key: item for item in relationship_checks_to_out(checks)}

    assert out["entry_formula"].rule.mode == "expected"
    assert out["entry_formula"].values[0].expected == 97001
    assert out["entry_formula"].common_value == 97001
    assert out["display_icon"].rule.mode == "equal"
    assert out["cmd_formula"].rule.mode == "expected"
    assert [field.expected for field in out["cmd_formula"].rule.fields] == [120001]
    assert [field.expected for field in out["cmd_formula"].values] == [120001]
    assert out["item_spec"].rule.mode == "expected"
    assert [value.expected for value in out["item_spec"].values] == [18282, 0, 0, -1, 0]
    assert out["item_spec"].common_value is None
    assert out["item_quality"].rule.mode == "allowed"
    assert out["item_quality"].rule.fields[0].allowed == [3, 4]
    assert out["item_quality"].values[0].allowed == [3, 4]
    assert out["item_quality"].common_value is None


def test_relationship_expected_and_forbidden_missing_semantics() -> None:
    """expected 字段空缺报 missing；forbidden 仅等于禁止值才报 mismatch。"""
    missing = make_costume(1)
    missing.db.item_template.spellid_1 = None
    check = next(c for c in check_costume_relationships(missing) if c.rule.key == "item_spec")
    assert check.status == "missing"
    assert check.common_value is None

    ok_forbidden = make_costume(3)
    ok_forbidden.dbc.item.id = 97004
    statuses = _statuses(ok_forbidden)
    assert statuses["reserved_id"] == "ok"
    assert statuses["entry_formula"] == "mismatch"

    missing_forbidden = make_costume(3)
    missing_forbidden.dbc.item.id = None
    assert _statuses(missing_forbidden)["reserved_id"] == "missing"

    single_missing = make_costume(1, model_folder="lichking")
    single_missing.dbc.creature_model_data.id = None
    check = next(
        c for c in check_costume_relationships(single_missing) if c.rule.key == "cmd_formula"
    )
    assert check.status == "missing"
    assert check.common_value is None


def test_required_fields_demand_a_channel() -> None:
    """必填字段清单含获取渠道：drop 与 vendor 至少一个；空图标报缺失。"""
    assert compute_required_fields(make_costume(1)).ok is True

    no_channel = compute_required_fields(make_costume(1, drop={"source": "creature"}))
    assert no_channel.ok is False
    assert [item.path for item in no_channel.missing] == ["drop"]

    vendor_only = make_costume(1, drop={"source": "creature"}, vendor={"npc_entry": 32216})
    assert compute_required_fields(vendor_only).ok is True

    no_icon = make_costume(1, dbc={"item": {"id": 97001, "display_id": None}})
    assert [item.path for item in compute_required_fields(no_icon).missing] == [
        "dbc.item.display_id"
    ]


def test_yaml_filename_uses_slug_and_repository_lists_costumes(
    resource_workspace: dict[str, Path],
) -> None:
    """YAML 文件名取 slug；仓库缓存与按 ID 读取都能读到变装类型。"""
    resources = resource_workspace["resources"]
    path = write_resource(resources, make_costume(1, slug="abomination"))
    assert path.relative_to(resources).as_posix() == "costumes/0001-abomination.yaml"

    listed = repo.list_resources_cached("costume")
    assert len(listed) == 1
    only = listed[0]
    assert isinstance(only, Costume)
    assert only.costume.display_id == 16174

    loaded = load_resource("costume", 1)
    assert isinstance(loaded, Costume)
    assert load_resource("mount", 1) is None


def test_update_costume_and_vendor_blocks_partial_merge(
    resource_workspace: dict[str, Path],
) -> None:
    """costume / vendor 块按字段集二级部分更新，未传字段保持现值。"""
    write_resource(resource_workspace["resources"], make_costume(1))

    updated = _update("costume", 1, costume={"cooldown": 60}, costume_type="人物", name="憎恶")
    assert isinstance(updated, Costume)
    assert updated.costume.cooldown == 60
    assert updated.costume.display_id == 16174
    assert updated.costume_type == "人物"
    assert updated.official_db.name == "憎恶"
    assert updated.vendor is None

    updated = _update("costume", 1, vendor={"npc_entry": 32216})
    assert isinstance(updated, Costume)
    assert updated.vendor is not None
    assert updated.vendor.npc_entry == 32216
    assert updated.vendor.extended_cost is None

    updated = _update("costume", 1, vendor={"extended_cost": 7})
    assert isinstance(updated, Costume)
    assert updated.vendor is not None
    assert updated.vendor.npc_entry == 32216
    assert updated.vendor.extended_cost == 7


def test_update_rejects_invalid_costume_type_before_save(
    resource_workspace: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """词表外的 costume_type 在落盘重验时被拒，save_resource 不被调用、磁盘不变。"""
    write_resource(resource_workspace["resources"], make_costume(1, costume_type="人物"))
    saved: list[object] = []
    monkeypatch.setattr(update_svc, "save_resource", saved.append)

    with pytest.raises(ValidationError, match="未知 costume_type"):
        _update("costume", 1, costume_type="坐骑")

    assert saved == []
    reloaded = load_resource("costume", 1)
    assert isinstance(reloaded, Costume)
    assert reloaded.costume_type == "人物"


def test_create_patch_job_for_costume(resource_workspace: dict[str, Path]) -> None:
    """变装可建补丁任务：job id 取 costume_NNNN，名称/目录位回落短名。"""
    write_resource(
        resource_workspace["resources"],
        make_costume(1, slug="abomination", official_db={"name": "伪装宝珠·憎恶"}),
    )

    manifest = create_patch_job("costume", 1)

    assert manifest.job_id == "costume_0001"
    assert manifest.resource_type == "costume"
    assert manifest.resource_name == "伪装宝珠·憎恶"
    assert manifest.resource_model_folder == "abomination"
    assert manifest.status == "requested"
    assert (resource_workspace["patch_jobs"] / "costume_0001" / "job.json").is_file()
    assert get_patch_job("costume_0001") is not None


def test_lineup_gate_applies_to_costumes() -> None:
    """阵容门对变装同口径：仅调试通过且 testing/official 进阵容。"""
    snapshot = lineup.derive_lineup(
        [
            make_costume(1, debug_status=DebugStatus.PASSED, added_status=AddedStatus.TESTING),
            make_costume(2),
        ]
    )
    assert snapshot.job_ids == frozenset({"costume_0001"})
    assert [exclusion.job_id for exclusion in snapshot.excluded] == ["costume_0002"]
