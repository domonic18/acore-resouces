"""物品建档导入器（item_adoption 纯函数 + CLI ``adopt-item``）单元测试。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from typer.testing import CliRunner

from app.cli.resource import app
from app.core.config import settings
from app.dbc import query as dbc_query
from app.dbc import reader as dbc_reader
from app.patches.db_applier import mysql as db_mysql
from app.patches.db_applier.errors import DbApplyError
from app.resources import store
from app.resources.item_adoption import (
    ItemBuildSpec,
    build_item,
    compose_dbc_item,
    to_yaml_dict,
)
from app.resources.item_adoption_sql import (
    ITEM_TEMPLATE_COLUMNS,
    item_template_from_row,
    parse_contents,
    parse_item_template,
    parse_loot_refs,
    parse_quest_refs,
    parse_rows,
    parse_vendor_refs,
    sql_item_template,
    sql_loot_refs,
    sql_quest_refs,
)
from app.schemas.dbc import ItemDisplayInfoEntry
from app.schemas.resource import Item
from app.schemas.sql import ItemTemplate
from tests.factories import make_item, make_wdbc, write_resource

runner = CliRunner()

_TEMPLATE_COLUMNS = [column for column, _ in ITEM_TEMPLATE_COLUMNS]


def _template_tsv(**overrides: str) -> str:
    row = (
        dict.fromkeys(_TEMPLATE_COLUMNS, "0")
        | {
            "entry": "90001",
            "name": "测试物品",
            "displayid": "37851",
            "spellcooldown_1": "-1",
            "spellcategorycooldown_1": "-1",
            "VerifiedBuild": "12340",
            "description": "",
        }
        | overrides
    )
    return "\t".join(row[column] for column in _TEMPLATE_COLUMNS)


def _dbc_record(entry: int, **overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "ClassID": 0,
        "SubclassID": 0,
        "Material": 0,
        "DisplayInfoID": 37851,
        "InventoryType": 0,
        "SheatheType": 0,
    } | overrides
    return {
        "file": "Item.dbc",
        "record_id": entry,
        "index": 1,
        "fields": [
            {"name": name, "type": "uint32", "value": value} for name, value in values.items()
        ],
    }


class _FakeSources:
    """假测试库 / DBC：按 SQL 形态返回固定输出并记录查询。"""

    def __init__(self) -> None:
        self.queries: list[str] = []
        self.template = _template_tsv()
        self.contents = ""
        self.loot = ""
        self.vendor = ""
        self.quests = ""
        self.dbc_record = _dbc_record(90001)
        self.icon: str | None = "INV_Test"
        self.mysql_error: Exception | None = None

    def run_mysql(self, sql: str) -> str:
        self.queries.append(sql)
        if self.mysql_error is not None:
            raise self.mysql_error
        if "FROM `item_template`" in sql:
            return self.template
        if "FROM `item_loot_template`" in sql:
            return self.contents
        if "UNION ALL" in sql:
            return self.loot
        if "FROM `npc_vendor`" in sql:
            return self.vendor
        if "FROM `quest_template`" in sql:
            return self.quests
        raise AssertionError(f"未预期的 SQL：{sql}")


@pytest.fixture()
def fake_sources(
    resource_workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> _FakeSources:
    """隔离 SQL / DBC / 图标数据源：默认模板与 DBC 一致、无告警。"""
    src = _FakeSources()
    dbc_dir = resource_workspace["root"] / "dbc"
    dbc_dir.mkdir(parents=True, exist_ok=True)
    (dbc_dir / "Item.dbc").write_bytes(make_wdbc([[90099, 0, 0, 0, 7, 37851, 0, 0]], field_count=8))
    monkeypatch.setattr(settings, "wow_dbc_dir", dbc_dir)
    monkeypatch.setattr(db_mysql, "run_mysql", src.run_mysql)
    monkeypatch.setattr(
        dbc_reader,
        "get_record",
        lambda file, record_id, **kw: (
            src.dbc_record if file == "Item.dbc" and src.dbc_record else None
        ),
    )
    monkeypatch.setattr(
        dbc_query,
        "get_item_display_info",
        lambda record_id: (
            ItemDisplayInfoEntry(id=record_id, icon_name=src.icon) if src.icon else None
        ),
    )
    return src


# -- 纯函数 --------------------------------------------------------------------


def test_parse_rows_unescapes_nulls_and_short_rows() -> None:
    rows = parse_rows(
        "1\tNULL\ta\\tb\\nc\\\\d\n5\n",
        ["id", "empty", "text"],
    )
    assert rows == [
        {"id": "1", "empty": None, "text": "a\tb\nc\\d"},
        {"id": "5", "empty": None, "text": None},
    ]


def test_sql_builders_cover_expected_tables() -> None:
    assert "FROM `item_template` WHERE `entry` = 90001" in sql_item_template(90001)
    loot_sql = sql_loot_refs(90100)
    assert "creature_loot_template" in loot_sql and "gameobject_loot_template" in loot_sql
    assert "UNION ALL" in loot_sql and "ORDER BY `source`,`Entry`" in loot_sql
    quest_sql = sql_quest_refs(90007)
    assert "`RewardItem4` = 90007" in quest_sql and "ORDER BY `ID`" in quest_sql


def test_item_template_columns_cover_model_fields() -> None:
    """列映射派生自 ItemTemplate：字段全覆盖、随声明顺序、仅 alias 列与字段名不同、列名无重复。"""
    fields = [field for _, field in ITEM_TEMPLATE_COLUMNS]
    assert fields == list(ItemTemplate.model_fields)
    assert ("class", "class_") in ITEM_TEMPLATE_COLUMNS
    # 物品通用列必须按 item_template 真实列名声明（CamelCase），不得再引入蛇形字段名
    assert ("FlagsExtra", "FlagsExtra") in ITEM_TEMPLATE_COLUMNS
    assert {"SoundOverrideSubclass", "FlagsExtra", "BagFamily", "ContainerSlots"} <= set(
        ItemTemplate.model_fields
    )
    aliased = {field.alias for field in ItemTemplate.model_fields.values() if field.alias}
    assert {column for column, field in ITEM_TEMPLATE_COLUMNS if column != field} == aliased
    columns = [column for column, _ in ITEM_TEMPLATE_COLUMNS]
    assert len(columns) == len(set(columns))


def test_item_template_from_row_sets_explicit_fields_and_parse_empty() -> None:
    assert parse_item_template("") is None
    template = parse_item_template(
        _template_tsv(entry="90001", name="测试物品", displayid="37851", description="")
    )
    assert template is not None
    assert template.entry == 90001 and template.name == "测试物品"
    assert template.displayid == 37851 and template.class_ == 0
    assert template.description is None
    assert "description" in template.model_fields_set

    row = dict(zip(_TEMPLATE_COLUMNS, _template_tsv().split("\t"), strict=True))
    row["description"] = None
    for column in ("maxcount", "FlagsExtra"):
        row[column] = None
    built = item_template_from_row(row)
    assert built.description is None
    assert "description" in built.model_fields_set
    assert "maxcount" not in built.model_fields_set


def test_parse_contents_refs_and_quest_slots() -> None:
    contents = parse_contents("90001\t90099\t97.2\t1\t2\t0\t1\n")
    assert contents[0].item == 90099 and contents[0].chance == 97.2
    assert contents[0].min_count == 1 and contents[0].max_count == 2

    loot = parse_loot_refs(
        "creature\t16028\t90100\t3\t2\t2\t1\ngameobject\t17000\t90100\t0.25\t1\t1\t1\n"
    )
    assert [(a.source, a.entry, a.rate) for a in loot] == [
        ("creature", 16028, 0.03),
        ("gameobject", 17000, 0.0025),
    ]

    vendor = parse_vendor_refs("19227\t90001\t0\t0\t20004\n")
    assert vendor[0].npc_entry == 19227 and vendor[0].extended_cost == 20004

    quests = parse_quest_refs(
        "11354\t0\t0\t90007\t1\t0\t0\t0\t0\n11355\t90007\t2\t0\t0\t0\t0\t0\t0\n"
        "11356\t90001\t1\t0\t0\t0\t0\t0\t0\n",
        90007,
    )
    assert [(q.quest_id, q.slot, q.count) for q in quests] == [
        (11354, 2, 1),
        (11355, 1, 2),
    ]


def test_compose_dbc_item_prefers_template_and_warns() -> None:
    template = parse_item_template(
        _template_tsv(entry="90008", displayid="2588", **{"class": "10"})
    )
    assert template is not None
    dbc, warnings = compose_dbc_item(
        {
            "ClassID": 0,
            "SubclassID": 0,
            "Material": 0,
            "DisplayInfoID": 105775,
            "InventoryType": 0,
            "SheatheType": 0,
        },
        template,
    )
    assert dbc.id == 90008
    assert dbc.class_ == 10 and dbc.display_id == 2588
    assert any("ClassID=0" in warning for warning in warnings)
    assert any("DisplayInfoID=105775" in warning for warning in warnings)
    assert len(warnings) == 2

    missing, missing_warnings = compose_dbc_item(None, template)
    assert missing.class_ == 10 and missing.display_id == 2588
    assert len(missing_warnings) == 1 and "未找到" in missing_warnings[0]


def test_to_yaml_dict_compact_alias_and_explicit_fields() -> None:
    template = parse_item_template(
        _template_tsv(displayid="37851", description="", maxcount="NULL")
    )
    assert template is not None
    dbc, _ = compose_dbc_item(_dbc_record(90001), template)
    item = build_item(
        ItemBuildSpec(
            item_id=3,
            template=template,
            dbc_item=dbc,
            icon_name="INV_Test",
            acquisition=[],
            contents=[{"item": 90099, "chance": 100}],
            item_type="容器",
            slug="demo-pack",
        )
    )
    data = to_yaml_dict(item)
    assert "resource_type" not in data
    assert data["id"] == 3 and data["slug"] == "demo-pack" and data["item_type"] == "容器"
    assert data["official_db"] == {"name": "测试物品", "icon_name": "INV_Test"}
    assert data["acquisition"] == []
    assert data["contents"] == [{"item": 90099, "chance": 100.0}]
    assert data["dbc"]["item"]["class"] == 0 and "class_" not in data["dbc"]["item"]
    template_block = data["db"]["item_template"]
    assert template_block["class"] == 0 and "class_" not in template_block
    assert "description" in template_block
    assert "maxcount" not in template_block


# -- CLI adopt-item ------------------------------------------------------------


def _item_yamls(resources: Path) -> list[Path]:
    items_dir = resources / "items"
    return sorted(items_dir.glob("*.yaml")) if items_dir.is_dir() else []


def test_cli_adopt_item_prints_yaml(
    fake_sources: _FakeSources, resource_workspace: dict[str, Path]
) -> None:
    fake_sources.contents = "90001\t90099\t100\t1\t2\t0\t1\n"
    fake_sources.loot = "creature\t16028\t90001\t3\t2\t2\t1\n"
    fake_sources.vendor = "19227\t90001\t0\t0\t20004\n"
    fake_sources.quests = "11354\t90001\t1\t0\t0\t0\t0\t0\t0\n"

    result = runner.invoke(
        app,
        ["adopt-item", "--entry", "90001", "--slug", "demo-item", "--item-type", "容器"],
    )

    assert result.exit_code == 0, result.output
    assert len(fake_sources.queries) == 5
    data = yaml.safe_load(result.stdout)
    assert data["id"] == 1
    assert data["slug"] == "demo-item" and data["item_type"] == "容器"
    assert data["official_db"] == {"name": "测试物品", "icon_name": "INV_Test"}
    loot, vendor, quest = data["acquisition"]
    assert loot["channel"] == "loot" and loot["entry"] == 16028 and loot["rate"] == 0.03
    assert vendor["channel"] == "vendor" and vendor["npc_entry"] == 19227
    assert vendor["extended_cost"] == 20004
    assert quest["channel"] == "quest_reward" and quest["quest_id"] == 11354
    assert quest["slot"] == 1
    assert data["contents"][0]["item"] == 90099
    assert _item_yamls(resource_workspace["resources"]) == []


def test_cli_adopt_item_write_uses_next_id_and_compact_yaml(
    fake_sources: _FakeSources, resource_workspace: dict[str, Path]
) -> None:
    resources = resource_workspace["resources"]
    write_resource(resources, make_item(4))

    result = runner.invoke(
        app,
        ["adopt-item", "--entry", "90001", "--slug", "pack-5", "--item-type", "容器", "--write"],
    )

    assert result.exit_code == 0, result.output
    path = resources / "items" / "0005-pack-5.yaml"
    assert path.is_file()
    raw = path.read_text(encoding="utf-8")
    assert "class:" in raw and "class_" not in raw
    assert "resource_type" not in raw
    loaded = store.load_resource("item", 5)
    assert isinstance(loaded, Item)
    assert loaded.official_db.name == "测试物品"
    assert loaded.db.item_template.entry == 90001


def test_cli_adopt_item_rejects_bad_type_slug_and_missing_row(
    fake_sources: _FakeSources,
) -> None:
    bad_type = runner.invoke(app, ["adopt-item", "--entry", "90001", "--item-type", "武器"])
    assert bad_type.exit_code == 1 and "未知物品类型" in bad_type.output

    bad_slug = runner.invoke(app, ["adopt-item", "--entry", "90001", "--slug", "Bad_Slug"])
    assert bad_slug.exit_code == 1 and "建档失败" in bad_slug.output

    fake_sources.template = ""
    missing = runner.invoke(app, ["adopt-item", "--entry", "999999"])
    assert missing.exit_code == 1 and "未找到" in missing.output

    fake_sources.mysql_error = DbApplyError("容器不存在")
    failed = runner.invoke(app, ["adopt-item", "--entry", "90001"])
    assert failed.exit_code == 1 and "建档失败" in failed.output


def test_cli_adopt_item_blocks_on_rule_errors(
    fake_sources: _FakeSources, resource_workspace: dict[str, Path]
) -> None:
    resources = resource_workspace["resources"]
    fake_sources.template = _template_tsv(entry="1234")
    fake_sources.dbc_record = _dbc_record(1234)
    low_entry = runner.invoke(app, ["adopt-item", "--entry", "1234", "--write"])
    assert low_entry.exit_code == 1
    assert "entry_below_custom_min" in low_entry.output
    assert _item_yamls(resources) == []

    fake_sources.template = _template_tsv()
    fake_sources.dbc_record = _dbc_record(90001)
    fake_sources.contents = "90001\t90099\t100\t1\t1\t0\t1\n"
    not_container = runner.invoke(app, ["adopt-item", "--entry", "90001", "--write"])
    assert not_container.exit_code == 1
    assert "contents_require_container" in not_container.output
    assert _item_yamls(resources) == []
