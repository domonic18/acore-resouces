"""物品资源的 schema、仓库缓存、关联与规则校验、更新服务、流程与预览接线单元测试。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.audit.mount_flow import get_mount_flow_state
from app.audit.mount_view import build_patch_preview
from app.cli.resource import _collect_resource_issues
from app.core.config import settings
from app.main import app
from app.resources import repository as repo
from app.resources.item_validation import check_item_relationships, check_item_rules
from app.resources.repository import resource_slug
from app.resources.store import load_resource
from app.resources.validation import ID_CHECKED_RESOURCE_TYPES, check_duplicate_resource_ids
from app.schemas.item import LootAcquisition
from app.schemas.resource import Resource
from tests.factories import make_item, make_mount, make_wdbc, write_resource
from tests.unit.test_resource_update import _update

client = TestClient(app)


def _statuses(resource: Resource) -> dict[str, str]:
    return {check.rule.key: check.status for check in check_item_relationships(resource)}


def _codes(resource: Resource, peers: list[Resource] | None = None) -> list[str]:
    return [issue.code for issue in check_item_rules(resource, peers=peers or [])]


def _item_dbc(dbc_dir: Path, ids: list[int]) -> None:
    """在临时 wow-dbc 目录写出 Item.dbc（8 列 uint32，ID 在首列）。"""
    dbc_dir.mkdir(parents=True, exist_ok=True)
    rows = [[item_id, 0, 0, 0, 7, 37851, 0, 0] for item_id in ids]
    (dbc_dir / "Item.dbc").write_bytes(make_wdbc(rows, field_count=8))


def _loot(entry: int = 16028) -> dict[str, object]:
    return {"channel": "loot", "entry": entry, "rate": 0.03}


def _quest(quest_id: int = 100, slot: int = 1) -> dict[str, object]:
    return {"channel": "quest_reward", "quest_id": quest_id, "slot": slot}


def test_item_schema_rejects_model_folder_and_unknown_type() -> None:
    """物品无模型目录（model_folder 恒空）；item_type 只接受受控词表；渠道判别输入。"""
    with pytest.raises(ValidationError, match="model_folder 必须为空"):
        make_item(1, model_folder="x")
    with pytest.raises(ValidationError, match="未知 item_type"):
        make_item(1, item_type="武器")

    item = make_item(1, item_type="消耗品", acquisition=[_loot()])
    assert item.resource_type == "item"
    assert item.model_folder is None
    assert item.slug == "item-1" and resource_slug(item) == "item-1"
    assert isinstance(item.acquisition[0], LootAcquisition)
    assert resource_slug(make_item(2, slug=None, official_db={"name": "某物品"})) == "某物品"


def test_item_yaml_roundtrip_repository_and_sqlite(resource_workspace: dict[str, Path]) -> None:
    """物品经 save_resource 落 items/ 目录并同步 SQLite 缓存（含 item_type 扩展列）。"""
    resources = resource_workspace["resources"]
    path = write_resource(
        resources,
        make_item(1, item_type="容器", contents=[{"item": 90099, "chance": 100}]),
    )
    assert path.relative_to(resources).as_posix() == "items/0001-item-1.yaml"

    listed = repo.list_resources_cached("item")
    assert len(listed) == 1
    only = listed[0]
    assert only.resource_type == "item"
    assert only.item_type == "容器"
    assert only.contents[0].item == 90099

    loaded = load_resource("item", 1)
    assert loaded is not None and loaded.resource_type == "item"
    assert load_resource("mount", 1) is None


def test_item_relationship_checks_ok_and_mismatch() -> None:
    """默认夹具四组关系全部 ok；任一字段不一致即报 mismatch。"""
    assert _statuses(make_item(1)) == {
        "entry_formula": "ok",
        "class_consistency": "ok",
        "subclass_consistency": "ok",
        "display_icon": "ok",
    }

    entry = make_item(1)
    entry.db.item_template.entry = 90099
    assert _statuses(entry)["entry_formula"] == "mismatch"

    klass = make_item(1)
    klass.dbc.item.class_ = 4
    assert _statuses(klass)["class_consistency"] == "mismatch"

    subclass = make_item(1)
    subclass.db.item_template.subclass = 2
    assert _statuses(subclass)["subclass_consistency"] == "mismatch"

    display = make_item(1)
    display.db.item_template.displayid = 6506
    assert _statuses(display)["display_icon"] == "mismatch"


def test_item_rules_entry_floor_and_explicit_template_fields() -> None:
    """entry / DBC ID 低于自定义段下界报错；item_template 缺显式字段报错。"""
    below = _codes(make_item(1, entry=1234))
    assert below.count("entry_below_custom_min") == 2

    raw = make_item(1).model_dump()
    raw["db"]["item_template"].pop("Flags")
    raw["db"]["item_template"].pop("sheath")
    stale = type(make_item(1)).model_validate(raw)
    issues = check_item_rules(stale)
    missing = next(issue for issue in issues if issue.code == "template_fields_missing")
    assert missing.severity == "error"
    assert "Flags" in missing.message and "sheath" in missing.message


def test_item_rules_contents_container_and_channel_rules(
    resource_workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """contents 须为容器；无渠道 warning；概率/数量范围与 Item.dbc 存在性。"""
    dbc_dir = resource_workspace["root"] / "dbc"
    _item_dbc(dbc_dir, [90099])
    monkeypatch.setattr(settings, "wow_dbc_dir", dbc_dir)

    not_container = make_item(
        1, contents=[{"item": 90099, "chance": 100, "min_count": 3, "max_count": 1}]
    )
    codes = _codes(not_container)
    assert "contents_require_container" in codes
    assert "content_count_range" in codes
    assert "content_item_missing" not in codes

    out_of_range = make_item(
        2,
        item_type="容器",
        contents=[
            {"item": 90099, "chance": 150},
            {"item": 55555, "chance": 1},
        ],
    )
    codes = _codes(out_of_range)
    assert "content_chance_range" in codes
    assert "content_item_missing" in codes
    assert "no_acquisition_channel" not in codes

    empty = _codes(make_item(3))
    assert "no_acquisition_channel" in empty
    assert "content_item_missing" not in empty


def test_item_rules_missing_dbc_warns_and_skips_existence(
    resource_workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Item.dbc 缺失时只报 warning 并跳过 contents 存在性校验。"""
    monkeypatch.setattr(settings, "wow_dbc_dir", resource_workspace["root"] / "no-dbc")
    item = make_item(1, item_type="容器", contents=[{"item": 90099, "chance": 100}])
    codes = _codes(item)
    assert "item_dbc_unavailable" in codes
    assert "content_item_missing" not in codes


def test_item_rules_channel_duplicates_and_peer_quest_conflict(
    resource_workspace: dict[str, Path],
) -> None:
    """同一 item 内渠道重复报错；任务奖励槽位被其它物品占用报冲突。"""
    duplicate = make_item(1, acquisition=[_loot(16028), _loot(16028), _quest(7, 1), _quest(7, 1)])
    codes = _codes(duplicate)
    assert "loot_channel_duplicate" in codes
    assert "quest_slot_duplicate" in codes

    owner = make_item(2, acquisition=[_quest(7, 1)])
    intruder = make_item(1, acquisition=[_quest(7, 1)])
    codes = _codes(intruder, peers=[owner, intruder])
    assert "quest_slot_conflict" in codes
    assert "quest_slot_duplicate" not in codes


def test_rules_reject_non_item_blocks() -> None:
    """物品写了坐骑 / 变装的掉落或生物块（非默认值）即报 non_item_block error。"""
    assert "non_item_block" not in _codes(make_item(1))

    with_drop = make_item(1, drop={"entry": 16028, "rate": 0.03})
    assert _codes(with_drop).count("non_item_block") == 1

    raw = make_item(2).model_dump()
    raw["dbc"]["spell"]["visual_id"] = 9001
    raw["db"]["creature_template"]["entry"] = 9002
    issue_codes = _codes(type(make_item(2)).model_validate(raw))
    assert issue_codes.count("non_item_block") == 2


def test_duplicate_ids_checked_across_mount_and_item() -> None:
    """物品进入跨类型全局唯一 ID 检查范围（与坐骑共享 Item.dbc / item_template）。"""
    assert "item" in ID_CHECKED_RESOURCE_TYPES
    item = make_item(1, entry=91234)
    mount = make_mount(1, dbc={"item": {"id": 91234}})
    mount.db.item_template.entry = 91234
    issues = check_duplicate_resource_ids([mount, item], focus_resource=item)
    assert {issue.field.path for issue in issues} == {
        "dbc.item.id",
        "db.item_template.entry",
    }


def test_update_item_fields_and_blocks(resource_workspace: dict[str, Path]) -> None:
    """item_type / external_sql_owner 直写，acquisition / contents 整表替换。"""
    write_resource(resource_workspace["resources"], make_item(1))

    updated = _update(
        "item",
        1,
        item_type="容器",
        external_sql_owner="mod-challenge-modes",
        acquisition=[_loot()],
        contents=[{"item": 90099, "chance": 50}],
    )
    assert updated.item_type == "容器"
    assert updated.external_sql_owner == "mod-challenge-modes"
    assert [channel.channel for channel in updated.acquisition] == ["loot"]
    assert updated.contents[0].item == 90099

    cleared = _update("item", 1, external_sql_owner=None, acquisition=[], contents=None)
    assert cleared.external_sql_owner is None
    assert cleared.acquisition == []
    assert cleared.contents == []

    with pytest.raises(ValidationError, match="未知 item_type"):
        _update("item", 1, item_type="武器")


def test_cli_collect_issues_exempts_item_model_folder(resource_workspace: dict[str, Path]) -> None:
    """CLI 校验：物品不因缺 model_folder 报错；物品规则 error 进错误列表。"""
    errors, _relationships, notes = _collect_resource_issues([make_item(1)])
    assert not any("缺少 model_folder" in line for line in errors)
    assert not errors

    errors, _relationships, notes = _collect_resource_issues([make_item(2, entry=1234)])
    assert any("entry_below_custom_min" in line for line in errors)
    assert any("no_acquisition_channel" in line for line in notes)


def test_build_patch_preview_for_item_and_external_sql_owner(
    resource_workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """预览：Item.dbc + item_template 计划、无模型目录不查资产；外部 SQL 警告。"""
    dbc_dir = resource_workspace["root"] / "dbc"
    _item_dbc(dbc_dir, [90099])
    monkeypatch.setattr(settings, "wow_dbc_dir", dbc_dir)

    item = make_item(
        1,
        item_type="容器",
        acquisition=[_loot()],
        contents=[{"item": 90099, "chance": 100}],
        external_sql_owner="mod-challenge-modes",
    )
    preview = build_patch_preview(item)
    assert preview.model_folder is None
    assert preview.assets.exists is False and preview.assets.m2_files == []
    assert preview.ready is True
    codes = [issue.code for issue in preview.issues]
    assert "external_sql_owner" in codes
    assert "missing_required_field" not in codes
    assert [plan.dbc_file for plan in preview.dbc_plan.plans] == ["Item.dbc"]
    assert preview.dbc_plan.plans[0].operations[0].fields["DisplayInfoID"] == 37851
    assert [table.name for table in preview.sql_plan.tables] == ["item_template"]


def test_build_patch_preview_blocks_on_item_rule_errors(
    resource_workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """contents 缺容器身份 / 内容物不在 Item.dbc → 预览 error 级问题，ready False。"""
    dbc_dir = resource_workspace["root"] / "dbc"
    _item_dbc(dbc_dir, [90099])
    monkeypatch.setattr(settings, "wow_dbc_dir", dbc_dir)

    broken = make_item(
        1,
        item_type="其他",
        acquisition=[_loot()],
        contents=[{"item": 55555, "chance": 100}],
    )
    preview = build_patch_preview(broken)
    assert preview.ready is False
    codes = {issue.code for issue in preview.issues if issue.severity == "error"}
    assert {"contents_require_container", "content_item_missing"} <= codes


def test_item_flow_state_and_preview_routes(
    resource_workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """流程第 2 步视为就位、官方数据只要求物品链接；资源预览与补丁预览路由接受 item。"""
    dbc_dir = resource_workspace["root"] / "dbc"
    _item_dbc(dbc_dir, [12345])
    monkeypatch.setattr(settings, "wow_dbc_dir", dbc_dir)

    item = make_item(
        1,
        acquisition=[_loot()],
        official_db={
            "name": "测试物品",
            "item_wowhead_url": "https://www.wowhead.com/wotlk/item=90001",
        },
    )
    write_resource(resource_workspace["resources"], item)

    state = get_mount_flow_state(item)
    assert state.steps[1].message == "物品无模型文件"
    assert state.steps[3].message == "已补全"
    assert state.steps[4].message == "预检通过"

    model_resp = client.get("/api/preview/resource/item/1")
    assert model_resp.status_code == 200
    body = model_resp.json()
    assert body["resource_type"] == "item" and body["status"] == "not_found"
    assert body["message"] == "物品无 3D 模型预览"

    patch_resp = client.get("/api/patches/preview/item/1")
    assert patch_resp.status_code == 200
    assert patch_resp.json()["resource_type"] == "item"
    assert patch_resp.json()["ready"] is True
