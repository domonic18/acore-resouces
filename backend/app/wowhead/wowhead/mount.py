"""Wowhead 坐骑数据查询。"""

from __future__ import annotations

import json
import logging
from typing import Any, cast

from playwright.sync_api import Error as PlaywrightError

from app.wowhead.wowhead.browser import (
    _close_browser_page,
    _fetch_item_page,
    _find_mount_item_link,
    _find_mount_spell_link,
    _goto_with_retry,
    _new_browser_page,
    _parse_spell_page,
)
from app.wowhead.wowhead.errors import WowheadSearchError
from app.wowhead.wowhead.urls import (
    EXPANSIONS,
    _build_search_url,
    _extract_id_from_href,
    _item_wowhead_url,
    _make_absolute_url,
    _spell_path,
    _spell_wowhead_url,
)

logger = logging.getLogger(__name__)


def _search_mount_single(query: str, expansion: str, locale: str) -> dict[str, Any]:
    """单次查询：指定版本与语言。"""
    result: dict[str, object] = {
        "query": query,
        "expansion": expansion,
        "locale": locale,
        "url": None,
        "name_zh": None,
        "name_en": None,
        "description": None,
        "icon_name": None,
        "spell_id": None,
        "spell_wowhead_url": None,
        "item_id": None,
        "item_wowhead_url": None,
        "item_description": None,
        "flavor_text": None,
        "mount_id": None,
        "source": None,
        "confidence": "low",
        "error": None,
    }

    config = EXPANSIONS[expansion]
    spell_prefixes = config["spell_prefixes"] if locale == "zh" else [config["spell_prefixes"][-1]]
    item_prefixes = config["item_prefixes"] if locale == "zh" else [config["item_prefixes"][-1]]

    try:
        page = _new_browser_page()
        try:
            search_url = _build_search_url(query, expansion, locale)
            _goto_with_retry(page, search_url)

            mount_href = _find_mount_spell_link(page, query, spell_prefixes)
            if not mount_href:
                result["error"] = f"未在 {expansion} {locale} 搜索结果中找到坐骑法术链接"
                return result

            item_href = _find_mount_item_link(page, query, item_prefixes)
            item_id = _extract_id_from_href(item_href, "item") if item_href else None

            mount_href = _make_absolute_url(mount_href, locale)
            _goto_with_retry(page, mount_href)
            result["url"] = page.url

            parsed = _parse_spell_page(page, query, locale)
            result.update(parsed)
            result["item_id"] = item_id
            result["spell_wowhead_url"] = _spell_wowhead_url(
                cast(int | None, result.get("spell_id")),
                expansion,
                locale,
            )
            result["item_wowhead_url"] = _item_wowhead_url(
                item_id,
                expansion,
                locale,
            )

            item_page_data = _fetch_item_page(page, item_id, expansion, locale)
            result.update(item_page_data)

            confidence = "low"
            if result["name_en"] and result["description"]:
                confidence = "high"
            elif result["name_zh"] or result["name_en"]:
                confidence = "medium"
            result["confidence"] = confidence

        finally:
            _close_browser_page(page)
    except (WowheadSearchError, PlaywrightError) as exc:
        logger.exception("查询 Wowhead 时发生错误")
        result["error"] = f"查询异常: {exc}"

    return result


def _search_mount_by_id(spell_id: int, expansion: str, locale: str) -> dict[str, Any]:
    """根据 spell_id 直接获取法术页面数据。"""
    result: dict[str, object] = {
        "query": f"spell_id:{spell_id}",
        "expansion": expansion,
        "locale": locale,
        "url": None,
        "name_zh": None,
        "name_en": None,
        "description": None,
        "icon_name": None,
        "spell_id": spell_id,
        "spell_wowhead_url": None,
        "item_id": None,
        "item_wowhead_url": None,
        "mount_id": None,
        "source": None,
        "confidence": "low",
        "error": None,
    }

    url = f"https://www.wowhead.com{_spell_path(expansion, locale)}{spell_id}?locale={locale}"

    try:
        page = _new_browser_page()
        try:
            _goto_with_retry(page, url)
            result["url"] = page.url
            parsed = _parse_spell_page(page, "", locale)
            result.update(parsed)
            result["spell_wowhead_url"] = _spell_wowhead_url(
                cast(int | None, result.get("spell_id")),
                expansion,
                locale,
            )

            confidence = "low"
            if result["name_en"] and result["description"]:
                confidence = "high"
            elif result["name_zh"] or result["name_en"]:
                confidence = "medium"
            result["confidence"] = confidence

        finally:
            _close_browser_page(page)
    except (WowheadSearchError, PlaywrightError) as exc:
        logger.exception("查询 Wowhead 时发生错误")
        result["error"] = f"查询异常: {exc}"

    return result


def search_mount(query: str) -> dict[str, Any]:
    """查询 Wowhead 获取坐骑数据，自动回退版本与语言。

    回退顺序：
    1. WotLK 简体中文；
    2. 零售版简体中文；
    3. 零售版英文，若成功再用 spell_id 取回零售版中文数据核对中文名称。

    Args:
        query: 坐骑中文或英文名称。

    Returns:
        包含查询结果的字典；失败时包含 `error` 字段。
    """
    # 1. WotLK 中文
    result = _search_mount_single(query, "wotlk", "zh")
    if not result.get("error"):
        return result

    # 2. 零售版中文
    result = _search_mount_single(query, "retail", "zh")
    if not result.get("error"):
        return result

    # 3. 零售版英文
    result = _search_mount_single(query, "retail", "en")
    if not result.get("error"):
        spell_id = result.get("spell_id")
        item_id = result.get("item_id")
        if spell_id:
            cn_result = _search_mount_by_id(int(spell_id), "retail", "zh")
            if not cn_result.get("error"):
                # 英文结果保留英文原名，中文结果补全中文名称等字段
                result["name_zh"] = cn_result.get("name_zh") or result.get("name_zh")
                result["description"] = cn_result.get("description") or result.get("description")
                result["icon_name"] = cn_result.get("icon_name") or result.get("icon_name")
                result["mount_id"] = cn_result.get("mount_id") or result.get("mount_id")
                result["source"] = cn_result.get("source") or result.get("source")
                result["url"] = cn_result.get("url") or result.get("url")
                result["spell_wowhead_url"] = cn_result.get("spell_wowhead_url") or result.get(
                    "spell_wowhead_url"
                )
                result["item_wowhead_url"] = cn_result.get("item_wowhead_url") or result.get(
                    "item_wowhead_url"
                )
                result["confidence"] = cn_result.get("confidence") or result.get("confidence")
        if item_id:
            item_page = _new_browser_page()
            try:
                cn_item_data = _fetch_item_page(item_page, int(item_id), "retail", "zh")
                result["item_description"] = cn_item_data.get("item_description") or result.get(
                    "item_description"
                )
                result["flavor_text"] = cn_item_data.get("flavor_text") or result.get("flavor_text")
            finally:
                _close_browser_page(item_page)
        return result

    return result


def search_mount_json(query: str) -> str:
    """查询 Wowhead 并以 JSON 字符串返回结果。

    Args:
        query: 坐骑中文或英文名称。

    Returns:
        JSON 字符串，便于 CLI 直接打印。
    """
    return json.dumps(search_mount(query), ensure_ascii=False, indent=2)
