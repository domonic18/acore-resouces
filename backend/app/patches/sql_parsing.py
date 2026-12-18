"""SQL 文件共享解析常量与字面量助手。

补丁 SQL 生成（mount_builder._sql）与调试任务 SQL 校验/回滚
（db_applier）共用同一套 INSERT 解析；自定义物品边界见
``app.dbc.constants.CUSTOM_ITEM_MIN_ENTRY``。
"""

from __future__ import annotations

import re

INSERT_RE = re.compile(
    r"^INSERT INTO `(?P<table>\w+)` \((?P<columns>[^)]*)\)\nVALUES \((?P<values>.*)\);$",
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
