"""Wowhead URL 构造与解析。"""

from __future__ import annotations

import re
from typing import TypedDict
from urllib.parse import quote, unquote


class _ExpansionConfig(TypedDict):
    base_url: str
    spell_prefixes: list[str]
    item_prefixes: list[str]
    npc_prefixes: list[str]


EXPANSIONS: dict[str, _ExpansionConfig] = {
    "wotlk": {
        "base_url": "https://www.wowhead.com/wotlk",
        "spell_prefixes": ["/wotlk/cn/spell=", "/wotlk/spell="],
        "item_prefixes": ["/wotlk/cn/item=", "/wotlk/item="],
        "npc_prefixes": ["/wotlk/cn/npc=", "/wotlk/npc="],
    },
    "retail": {
        "base_url": "https://www.wowhead.com",
        "spell_prefixes": ["/cn/spell=", "/spell="],
        "item_prefixes": ["/cn/item=", "/item="],
        "npc_prefixes": ["/cn/npc=", "/npc="],
    },
}


def _spell_path(expansion: str, locale: str) -> str:
    """根据版本与语言构造法术页路径前缀。"""
    if expansion == "wotlk":
        return "/wotlk/cn/spell=" if locale == "zh" else "/wotlk/spell="
    return "/cn/spell=" if locale == "zh" else "/spell="


def _item_path(expansion: str, locale: str) -> str:
    """根据版本与语言构造物品页路径前缀。"""
    if expansion == "wotlk":
        return "/wotlk/cn/item=" if locale == "zh" else "/wotlk/item="
    return "/cn/item=" if locale == "zh" else "/item="


def _spell_wowhead_url(spell_id: int | None, expansion: str, locale: str) -> str | None:
    """构造法术页 Wowhead URL。"""
    if not spell_id:
        return None
    return f"https://www.wowhead.com{_spell_path(expansion, locale)}{spell_id}"


def _item_wowhead_url(item_id: int | None, expansion: str, locale: str) -> str | None:
    """构造物品页 Wowhead URL。"""
    if not item_id:
        return None
    return f"https://www.wowhead.com{_item_path(expansion, locale)}{item_id}"


def _npc_path(expansion: str, locale: str) -> str:
    """根据版本与语言构造 NPC 页路径前缀。"""
    if expansion == "wotlk":
        return "/wotlk/cn/npc=" if locale == "zh" else "/wotlk/npc="
    return "/cn/npc=" if locale == "zh" else "/npc="


def _npc_wowhead_url(npc_id: int | None, expansion: str, locale: str) -> str | None:
    """构造 NPC 页 Wowhead URL。"""
    if not npc_id:
        return None
    return f"https://www.wowhead.com{_npc_path(expansion, locale)}{npc_id}"


def _build_search_url(query: str, expansion: str, locale: str) -> str:
    """构建带 locale 的搜索 URL。"""
    base_url = EXPANSIONS[expansion]["base_url"]
    return f"{base_url}/search?q={quote(query)}&locale={locale}"


def _extract_id_from_href(href: str, prefix: str) -> int | None:
    """从 Wowhead URL 中提取指定前缀的数字 ID。

    支持的格式：/cn/spell=12345/name、/spell=12345/name、
    /wotlk/cn/spell=12345/name 等。
    """
    if not href:
        return None
    decoded = unquote(href)
    match = re.search(rf"/{prefix}=(\d+)", decoded)
    if match:
        return int(match.group(1))
    return None


def _make_absolute_url(href: str, locale: str) -> str:
    """将搜索结果中的相对 href 补全为绝对 URL 并附加 locale。"""
    if href.startswith("/"):
        href = f"https://www.wowhead.com{href}"
    if "?" not in href:
        href = f"{href}?locale={locale}"
    elif f"locale={locale}" not in href:
        href = f"{href}&locale={locale}"
    return href
