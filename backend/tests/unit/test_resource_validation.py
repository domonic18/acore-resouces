"""资源全局唯一 ID 重复校验测试。"""

from __future__ import annotations

from app.resources.validation import (
    check_duplicate_resource_ids,
    format_duplicate_issue,
)
from tests.factories import make_mount


def test_no_duplicates() -> None:
    resources = [
        make_mount(
            1,
            model_folder="a",
            dbc={
                "creature_model_data": {"id": 100},
                "creature_display_info": {"id": 200},
                "spell": {"id": 300, "visual_id": 400},
                "item": {"id": 500},
            },
            db={
                "creature_template": {"entry": 600},
                "creature_model_info": {"display_id": 200},
                "item_template": {"entry": 700},
            },
        ),
        make_mount(
            2,
            model_folder="b",
            dbc={
                "creature_model_data": {"id": 101},
                "creature_display_info": {"id": 201},
                "spell": {"id": 301, "visual_id": 401},
                "item": {"id": 501},
            },
            db={
                "creature_template": {"entry": 601},
                "creature_model_info": {"display_id": 201},
                "item_template": {"entry": 701},
            },
        ),
    ]
    assert check_duplicate_resource_ids(resources) == []


def test_duplicate_creature_display_info_id() -> None:
    resources = [
        make_mount(1, model_folder="a", dbc={"creature_display_info": {"id": 200}}),
        make_mount(2, model_folder="b", dbc={"creature_display_info": {"id": 200}}),
    ]
    issues = check_duplicate_resource_ids(resources)
    assert len(issues) == 1
    issue = issues[0]
    assert issue.field.path == "dbc.creature_display_info.id"
    assert issue.value == 200
    assert sorted(issue.resources) == [(1, "a"), (2, "b")]


def test_multiple_duplicate_fields() -> None:
    resources = [
        make_mount(
            1,
            model_folder="a",
            dbc={"spell": {"id": 300, "visual_id": 400}},
            db={"creature_template": {"entry": 400}},
        ),
        make_mount(
            2,
            model_folder="b",
            dbc={"spell": {"id": 300, "visual_id": 400}},
            db={"creature_template": {"entry": 400}},
        ),
    ]
    issues = check_duplicate_resource_ids(resources)
    paths = {issue.field.path for issue in issues}
    assert paths == {
        "dbc.spell.id",
        "dbc.spell.visual_id",
        "db.creature_template.entry",
    }


def test_zero_negative_and_empty_ignored() -> None:
    resources = [
        make_mount(
            1, model_folder="a", dbc={"spell": {"id": 0}}, db={"item_template": {"entry": -1}}
        ),
        make_mount(
            2, model_folder="b", dbc={"spell": {"id": None}}, db={"item_template": {"entry": ""}}
        ),
    ]
    assert check_duplicate_resource_ids(resources) == []


def test_focus_resource_filter() -> None:
    a = make_mount(1, model_folder="a", dbc={"spell": {"id": 300}})
    b = make_mount(2, model_folder="b", dbc={"spell": {"id": 300}})
    c = make_mount(3, model_folder="c", dbc={"spell": {"id": 301}})
    issues = check_duplicate_resource_ids([a, b, c], focus_resource=c)
    assert issues == []

    issues = check_duplicate_resource_ids([a, b, c], focus_resource=a)
    assert len(issues) == 1
    assert issues[0].resources == [(1, "a"), (2, "b")]


def test_format_duplicate_issue() -> None:

    issue = check_duplicate_resource_ids(
        [
            make_mount(1, model_folder="alpha", dbc={"spell": {"id": 42}}),
            make_mount(2, model_folder="beta", dbc={"spell": {"id": 42}}),
        ]
    )[0]
    text = format_duplicate_issue(issue)
    assert "dbc.spell.id=42" in text
    assert "0001-alpha" in text
    assert "0002-beta" in text
