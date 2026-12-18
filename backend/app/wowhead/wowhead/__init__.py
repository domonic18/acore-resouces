"""Wowhead 数据查询服务门面。

提供基于 Playwright 的 Wowhead 查询能力，支持：
- WotLK 与零售版（retail）自动回退；
- 中文查询失败时使用英文原名查询，再回取中文版数据核对中文名称。

内部分为 config / urls / errors / extractors / browser / mount / pet / npc，
外部一律经本包门面引用 search_* 公共符号。
"""

from __future__ import annotations

from app.wowhead.wowhead.mount import search_mount, search_mount_json
from app.wowhead.wowhead.npc import search_npc, search_npc_json
from app.wowhead.wowhead.pet import search_pet, search_pet_json

__all__ = [
    "search_mount",
    "search_mount_json",
    "search_npc",
    "search_npc_json",
    "search_pet",
    "search_pet_json",
]
