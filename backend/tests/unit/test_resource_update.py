"""资源字段更新服务（app.resources.update）单元测试。

核心契约：部分更新只动请求显式携带的字段；按资源类型门控；假值按规则表回落；
落盘前做全局唯一 ID 校验，冲突时磁盘现值不变。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.resources import update as update_svc
from app.resources.store import load_resource
from app.schemas.dbc import CreatureDisplayInfo, CreatureModelData, Item, Spell
from app.schemas.resource import AddedStatus, DebugStatus, Resource
from app.schemas.resource_update import ResourceUpdateRequest
from app.schemas.sql import CreatureTemplate, ItemTemplate
from tests.factories import make_mount, make_npc, make_pet, write_resource


def _update(resource_type: str, resource_id: int, **fields: object) -> Resource:
    return update_svc.update_resource_fields(
        resource_type, resource_id, ResourceUpdateRequest(**fields)
    )


def test_partial_update_keeps_unset_fields_and_persists(
    resource_workspace: dict[str, Path],
) -> None:
    """只改请求携带的字段，其余保持现值，并落回 YAML 真相源。"""
    write_resource(
        resource_workspace["resources"],
        make_mount(
            1,
            mount_type="陆地坐骑",
            star_rating="三星",
            tags=["诺森德"],
            official_db={"name": "甲", "spell_icon_name": "inv_a"},
        ),
    )

    updated = _update("mount", 1, name="乙")

    assert updated.official_db.name == "乙"
    assert updated.mount_type == "陆地坐骑"
    assert updated.star_rating == "三星"
    assert updated.tags == ["诺森德"]
    assert updated.official_db.spell_icon_name == "inv_a"
    reloaded = load_resource("mount", 1)
    assert reloaded is not None
    assert reloaded.official_db.name == "乙"


def test_mount_only_fields_ignored_on_other_types(
    resource_workspace: dict[str, Path],
) -> None:
    """坐骑专属字段对宠物/NPC 不生效；各类型自有字段正常写入。"""
    write_resource(resource_workspace["resources"], make_pet(1, subtype="小动物"))
    write_resource(resource_workspace["resources"], make_npc(2, subtype="未指定"))

    pet = _update(
        "pet", 1, mount_type="飞行坐骑", star_rating="五星", rarity="稀有", pet_type="龙类"
    )
    npc = _update("npc", 2, pet_type="龙类", rarity="稀有", npc_type="恶魔", subtype="野兽")

    assert pet.rarity == "稀有"
    assert pet.pet_type == "龙类"
    assert pet.subtype == "小动物"
    assert npc.rarity == "稀有"
    assert npc.npc_type == "恶魔"
    assert npc.subtype == "野兽"


def test_falsy_values_fall_back_to_defaults(resource_workspace: dict[str, Path]) -> None:
    """显式传空的字段按规则表回落：列表→[]、状态位→待调试/未添加、备注→None。"""
    write_resource(
        resource_workspace["resources"],
        make_mount(
            1,
            notes="旧备注",
            tags=["a"],
            special_features=["双人骑乘"],
            debug_status=DebugStatus.PASSED,
            added_status=AddedStatus.OFFICIAL,
        ),
    )

    updated = _update(
        "mount",
        1,
        notes="",
        tags=[],
        special_features=[],
        debug_status=None,
        added_status=None,
    )

    assert updated.notes is None
    assert updated.tags == []
    assert updated.special_features == []
    assert updated.debug_status == DebugStatus.PENDING
    assert updated.added_status == AddedStatus.NOT_ADDED


def test_drop_partial_update_keeps_other_fields(resource_workspace: dict[str, Path]) -> None:
    """掉落挂点二级部分更新：只带掉率时 entry / 副本 / Boss 不动。"""
    write_resource(
        resource_workspace["resources"],
        make_mount(1, drop={"entry": 12345, "instance": "奥杜尔", "boss": "XT", "rate": 0.01}),
    )

    updated = _update("mount", 1, drop={"rate": 0.05})

    assert updated.drop.rate == 0.05
    assert updated.drop.entry == 12345
    assert updated.drop.instance == "奥杜尔"
    assert updated.drop.boss == "XT"
    assert updated.drop.set_lootid is False

    # set_lootid 单独可开；挂点没有 entry 时被 DropInfo 校验拒绝
    toggled = _update("mount", 1, drop={"set_lootid": True})
    assert toggled.drop.set_lootid is True
    with pytest.raises(ValidationError, match="set_lootid"):
        _update("mount", 1, drop={"entry": None})


def test_dbc_item_and_spell_whole_replace_and_reset(
    resource_workspace: dict[str, Path],
) -> None:
    """dbc_item / dbc_spell 整块替换；传 None 重置为默认空记录。"""
    write_resource(
        resource_workspace["resources"],
        make_mount(
            1,
            dbc={
                "item": {"id": 91000, "display_id": 98130},
                "spell": {"id": 80001, "name": "旧名"},
            },
        ),
    )

    updated = _update("mount", 1, dbc_item=Item(id=91999))

    assert updated.dbc.item.id == 91999
    assert updated.dbc.item.display_id is None, "整块替换：未携带的键不保留"
    assert updated.dbc.spell.name == "旧名"

    reset = _update("mount", 1, dbc_item=None, dbc_spell=None)

    assert reset.dbc.item == Item()
    assert reset.dbc.spell == Spell()


def test_dbc_blocks_merge_keeps_immutable_ids(resource_workspace: dict[str, Path]) -> None:
    """creature_model_data / creature_display_info 键级合并：只读键保持现值。"""
    write_resource(
        resource_workspace["resources"],
        make_mount(
            1,
            dbc={
                "creature_model_data": {
                    "id": 104000,
                    "flags": 2,
                    "model_name": "creature\\a\\a.m2",
                },
                "creature_display_info": {
                    "id": 140000,
                    "model_id": 104000,
                    "texture_variation_1": "A",
                },
            },
        ),
    )

    updated = _update(
        "mount",
        1,
        dbc_creature_model_data=CreatureModelData(
            id=99999, flags=8, model_name="creature\\b\\b.m2"
        ),
        dbc_creature_display_info=CreatureDisplayInfo(id=1, model_id=2, texture_variation_1="B"),
    )

    assert updated.dbc.creature_model_data.id == 104000
    assert updated.dbc.creature_model_data.flags == 8
    assert updated.dbc.creature_model_data.model_name == "creature\\b\\b.m2"
    assert updated.dbc.creature_display_info.id == 140000
    assert updated.dbc.creature_display_info.model_id == 104000
    assert updated.dbc.creature_display_info.texture_variation_1 == "B"


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        ("flags", "4", 4),
        ("model_scale", "1.5", 1.5),
        ("model_name", 123, "123"),
        ("flags", "abc", "abc"),
        ("collision_width", None, None),
    ],
)
def test_normalize_model_data_value(key: str, value: object, expected: object) -> None:
    """creature_model_data 值归一化：数值字符串转回数值，转不了的原样保留。"""
    assert update_svc._normalize_model_data_value(key, value) == expected


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        ("sound_id", "47", 47),
        ("scale", "0.5", 0.5),
        ("texture_variation_1", "", None),
        ("portrait_texture_name", None, None),
        ("sound_id", "x", "x"),
    ],
)
def test_normalize_display_info_value(key: str, value: object, expected: object) -> None:
    """creature_display_info 值归一化：空串视为未填，数值字符串转回数值。"""
    assert update_svc._normalize_display_info_value(key, value) == expected


def test_db_templates_whole_replace_and_reset(resource_workspace: dict[str, Path]) -> None:
    """db_item_template 整块替换且不影响 creature_template；传 None 重置。"""
    write_resource(
        resource_workspace["resources"],
        make_mount(
            1,
            db={
                "item_template": {"entry": 91000, "name": "旧物品"},
                "creature_template": {"entry": 9140000, "name": "旧生物"},
            },
        ),
    )

    updated = _update("mount", 1, db_item_template=ItemTemplate(entry=91999, name="新物品"))

    assert updated.db.item_template.entry == 91999
    assert updated.db.item_template.name == "新物品"
    assert updated.db.creature_template.name == "旧生物"

    reset = _update("mount", 1, db_item_template=None, db_creature_template=None)

    assert reset.db.item_template == ItemTemplate()
    assert reset.db.creature_template == CreatureTemplate()


def test_resource_not_found_raises(resource_workspace: dict[str, Path]) -> None:
    """资源不存在时抛 ResourceNotFoundError 并带上类型与 ID。"""
    with pytest.raises(update_svc.ResourceNotFoundError) as exc_info:
        _update("mount", 9999, name="无此资源")

    assert exc_info.value.resource_type == "mount"
    assert exc_info.value.resource_id == 9999


def test_duplicate_id_rejected_before_save(
    resource_workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """更新引入与其他坐骑重复的全局唯一 ID 时拒绝落盘。"""
    write_resource(
        resource_workspace["resources"],
        make_mount(1, model_folder="m1", dbc={"spell": {"id": 80001}}),
    )
    write_resource(
        resource_workspace["resources"],
        make_mount(2, model_folder="m2", dbc={"spell": {"id": 80002}}),
    )
    saved: list[Resource] = []
    monkeypatch.setattr(update_svc, "save_resource", saved.append)

    with pytest.raises(update_svc.DuplicateResourceIdError) as exc_info:
        _update("mount", 2, dbc_spell=Spell(id=80001, name="新名"))

    assert exc_info.value.issues == [
        {"field": "dbc.spell.id", "value": 80001, "resources": ["0001-m1", "0002-m2"]}
    ]
    assert saved == []
    unchanged = load_resource("mount", 2)
    assert unchanged is not None
    assert unchanged.dbc.spell.id == 80002
