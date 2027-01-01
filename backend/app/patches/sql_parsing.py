"""SQL 文件共享解析常量与字面量助手。

补丁 SQL 生成（mount_builder._sql）与调试任务 SQL 校验/回滚
（db_applier）共用同一套 INSERT 解析与 lootid 回填语句；自定义物品边界见
``app.dbc.constants.CUSTOM_ITEM_MIN_ENTRY``。
"""

from __future__ import annotations

import re

INSERT_RE = re.compile(
    r"^INSERT INTO `(?P<table>\w+)` \((?P<columns>[^)]*)\)\nVALUES \((?P<values>.*)\);$",
    re.MULTILINE,
)

LOOTID_BACKFILL_RE = re.compile(
    r"^UPDATE `creature_template` SET `lootid` = `entry` "
    r"WHERE `entry` = (?P<entry>\d+) AND `lootid` = 0;$",
    re.MULTILINE,
)


def split_sql_values(text: str) -> list[str]:
    """按逗号拆分 VALUES 列表，跳过单引号字符串内的逗号（'' 为转义）。"""
    values: list[str] = []
    buf: list[str] = []
    in_string = False
    i = 0
    while i < len(text):
        ch = text[i]
        if in_string:
            if ch == "'" and i + 1 < len(text) and text[i + 1] == "'":
                buf.append("''")
                i += 2
                continue
            if ch == "'":
                in_string = False
            buf.append(ch)
        elif ch == "'":
            in_string = True
            buf.append(ch)
        elif ch == ",":
            values.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    if buf:
        values.append("".join(buf).strip())
    return values


def render_lootid_backfill(entry: int) -> str:
    """生物 lootid = 0（无尸体掉落表，如阵营首领）时回填为自身 entry，掉落行才生效。"""
    return (
        f"UPDATE `creature_template` SET `lootid` = `entry` "
        f"WHERE `entry` = {entry} AND `lootid` = 0;"
    )


def render_lootid_restore(entry: int) -> str:
    """回填的逆操作：只在 lootid 仍等于回填值时还原为 0，不覆盖他人后续改的值。"""
    return (
        f"UPDATE `creature_template` SET `lootid` = 0 "
        f"WHERE `entry` = {entry} AND `lootid` = {entry};"
    )


def lootid_backfill_entries(text: str) -> list[int]:
    """提取 SQL 文本里 lootid 回填语句对应的生物 entry（去重保序）。"""
    entries: list[int] = []
    for match in LOOTID_BACKFILL_RE.finditer(text):
        entry = int(match.group("entry"))
        if entry not in entries:
            entries.append(entry)
    return entries
