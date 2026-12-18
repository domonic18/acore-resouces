"""Wowhead NPC 数据查询。"""

from __future__ import annotations

import contextlib
import json
import logging
import re
from typing import Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

from app.wowhead.wowhead.browser import (
    _close_browser_page,
    _find_pet_npc_link,
    _goto_with_retry,
    _new_browser_page,
    _safe_inner_text,
)
from app.wowhead.wowhead.errors import WowheadSearchError
from app.wowhead.wowhead.extractors import (
    _clean_npc_display_name,
    _extract_creature_type,
    _extract_creature_type_en,
    _extract_english_name,
)
from app.wowhead.wowhead.urls import (
    EXPANSIONS,
    _build_search_url,
    _extract_id_from_href,
    _make_absolute_url,
    _npc_wowhead_url,
)

logger = logging.getLogger(__name__)


def _parse_npc_page(page: Page, query: str, expansion: str, locale: str) -> dict[str, object]:
    """解析 NPC 详情页，提取名称、ID 与生物类型。"""
    body_text = page.inner_text("body")
    name = _clean_npc_display_name(_safe_inner_text(page.locator("h1").first) or query)
    npc_id = _extract_id_from_href(page.url, "npc")

    name_en = _extract_english_name(body_text)
    creature_type = _extract_creature_type(body_text)
    if locale == "en":
        name_en = name_en or name
        creature_type = _extract_creature_type_en(body_text) or creature_type

    # 中文页 h1 无 CJK 时视为未翻译（Wowhead 方括号标记），名称归入英文
    name_zh = None
    if locale == "zh" and re.search(r"[一-鿿]", name):
        name_zh = name

    return {
        "name_zh": name_zh,
        "name_en": name_en,
        "npc_id": npc_id,
        "npc_wowhead_url": _npc_wowhead_url(npc_id, expansion, locale),
        "creature_type": creature_type,
    }


def _search_npc_single(query: str, expansion: str, locale: str) -> dict[str, Any]:
    """单次 NPC 查询：指定版本与语言。"""
    result: dict[str, object] = {
        "query": query,
        "expansion": expansion,
        "locale": locale,
        "url": None,
        "name_zh": None,
        "name_en": None,
        "npc_id": None,
        "npc_wowhead_url": None,
        "creature_type": None,
        "confidence": "low",
        "error": None,
    }

    config = EXPANSIONS[expansion]
    npc_prefixes = config["npc_prefixes"] if locale == "zh" else [config["npc_prefixes"][-1]]

    try:
        page = _new_browser_page()
        try:
            search_url = _build_search_url(query, expansion, locale)
            _goto_with_retry(page, search_url)

            # 大结果集的 listview 渲染可能超出固定等待，显式等锚点出现
            with contextlib.suppress(PlaywrightError):
                page.wait_for_selector("a[href*='/npc=']", timeout=10000)

            npc_href = _find_pet_npc_link(page, query, npc_prefixes)
            if not npc_href:
                result["error"] = f"未在 {expansion} {locale} 搜索结果中找到 NPC 链接"
                return result

            npc_href = _make_absolute_url(npc_href, locale)
            _goto_with_retry(page, npc_href)
            result["url"] = page.url

            parsed = _parse_npc_page(page, query, expansion, locale)
            result.update(parsed)

            confidence = "low"
            if (result["name_zh"] or result["name_en"]) and result["creature_type"]:
                confidence = "high"
            elif result["name_zh"] or result["name_en"]:
                confidence = "medium"
            result["confidence"] = confidence

        finally:
            _close_browser_page(page)
    except (WowheadSearchError, PlaywrightError) as exc:
        logger.exception("查询 Wowhead NPC 时发生错误")
        result["error"] = f"查询异常: {exc}"

    return result


def _fetch_npc_cn(npc_id: int) -> dict[str, object]:
    """根据 npc_id 获取零售版中文 NPC 页数据，用于补全中文名称。"""
    result: dict[str, object] = {
        "name_zh": None,
        "creature_type": None,
        "url": None,
        "npc_wowhead_url": None,
        "error": None,
    }

    try:
        page = _new_browser_page()
        try:
            url = f"https://www.wowhead.com/cn/npc={npc_id}?locale=zh"
            _goto_with_retry(page, url)
            parsed = _parse_npc_page(page, "", "retail", "zh")
            result.update(parsed)
            result["url"] = page.url
            result["npc_wowhead_url"] = _npc_wowhead_url(npc_id, "retail", "zh")
        finally:
            _close_browser_page(page)
    except (WowheadSearchError, PlaywrightError) as exc:
        logger.warning("获取 NPC 中文页面失败: %s", exc)
        result["error"] = f"查询异常: {exc}"

    return result


def search_npc(query: str) -> dict[str, Any]:
    """查询 Wowhead 获取 NPC 官方数据，自动回退版本与语言。

    回退顺序：
    1. WotLK 简体中文；
    2. 零售版简体中文；
    3. 零售版英文，若成功再用 npc_id 取回零售版中文页面核对中文名称。

    Args:
        query: NPC 中文或英文名称。

    Returns:
        包含查询结果的字典；失败时包含 `error` 字段。
    """
    # 1. WotLK 中文（未拿到中文名时继续回退，说明该 NPC 中文未翻译）
    result = _search_npc_single(query, "wotlk", "zh")
    if not result.get("error") and result.get("name_zh"):
        return result

    # 2. 零售版中文
    result = _search_npc_single(query, "retail", "zh")
    if not result.get("error") and result.get("name_zh"):
        return result

    # 3. 零售版英文
    result = _search_npc_single(query, "retail", "en")
    if not result.get("error"):
        npc_id = result.get("npc_id")
        if npc_id:
            cn_data = _fetch_npc_cn(int(npc_id))
            if not cn_data.get("error"):
                result["name_zh"] = cn_data.get("name_zh") or result.get("name_zh")
                result["creature_type"] = cn_data.get("creature_type") or result.get(
                    "creature_type"
                )
                result["url"] = cn_data.get("url") or result.get("url")
                result["npc_wowhead_url"] = cn_data.get("npc_wowhead_url") or result.get(
                    "npc_wowhead_url"
                )
        return result

    return result


def search_npc_json(query: str) -> str:
    """查询 Wowhead NPC 并以 JSON 字符串返回结果。

    Args:
        query: NPC 中文或英文名称。

    Returns:
        JSON 字符串，便于 CLI 直接打印。
    """
    return json.dumps(search_npc(query), ensure_ascii=False, indent=2)
