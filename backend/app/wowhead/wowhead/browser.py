"""Playwright 浏览器生命周期、页面跳转与页面解析。"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page, sync_playwright

from app.wowhead.wowhead.config import REQUEST_TIMEOUT, WAIT_AFTER_GOTO
from app.wowhead.wowhead.errors import WowheadSearchError
from app.wowhead.wowhead.extractors import (
    _extract_description,
    _extract_description_en,
    _extract_english_name,
    _extract_flavor_text,
    _extract_flavor_text_en,
    _extract_icon_name,
    _extract_icon_name_en,
    _extract_item_description,
    _extract_item_description_en,
    _extract_mount_id,
    _extract_mount_id_en,
    _extract_source,
    _extract_source_en,
)
from app.wowhead.wowhead.urls import _extract_id_from_href, _item_path

logger = logging.getLogger(__name__)


def _safe_inner_text(locator: Locator) -> str | None:
    """安全地获取 locator 的 inner_text，不存在时返回 None。"""
    try:
        if locator.count() == 0:
            return None
        return locator.first.inner_text().strip()
    except PlaywrightError:
        return None


def _safe_href(locator: Locator) -> str | None:
    """安全地获取第一个匹配元素的 href。"""
    try:
        if locator.count() == 0:
            return None
        return locator.first.get_attribute("href")
    except PlaywrightError:
        return None


def _find_prefixed_link(
    page: Page,
    href_contains: str,
    prefixes: list[str],
    text_predicates: list[Callable[[str], bool]],
) -> str | None:
    """在搜索结果页按谓词顺序挑选第一个前缀匹配的链接。"""
    links = page.locator(f"a[href*='{href_contains}']").all()
    candidates: list[tuple[str, str]] = []
    for link in links:
        href = link.get_attribute("href")
        if href and any(href.startswith(prefix) for prefix in prefixes):
            candidates.append((href, (link.inner_text() or "").strip()))
    for predicate in text_predicates:
        for href, text in candidates:
            if predicate(text):
                return href
    return None


def _find_mount_spell_link(
    page: Page,
    query: str,
    prefixes: list[str],
) -> str | None:
    """在搜索结果页定位第一个坐骑法术链接。"""
    query_lower = query.lower()
    return _find_prefixed_link(
        page,
        "/spell=",
        prefixes,
        [
            # 优先匹配链接文本包含查询词
            lambda text: query_lower in text.lower(),
            # 其次返回第一个符合前缀的链接
            lambda _: True,
        ],
    )


def _find_mount_item_link(
    page: Page,
    query: str,
    prefixes: list[str],
) -> str | None:
    """在搜索结果页定位关联坐骑物品（缰绳）链接。"""
    query_lower = query.lower()
    return _find_prefixed_link(
        page,
        "/item=",
        prefixes,
        [
            # 优先匹配“缰绳/Reins”文本
            lambda text: "缰绳" in text or "Reins" in text,
            # 其次匹配查询词
            lambda text: query_lower in text.lower(),
            # 最后返回第一个符合前缀的链接
            lambda _: True,
        ],
    )


def _goto_with_retry(page: Page, url: str, retries: int = 2) -> None:
    """带重试的页面跳转，使用 domcontentloaded 策略。"""
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=REQUEST_TIMEOUT)
            page.wait_for_load_state("domcontentloaded", timeout=REQUEST_TIMEOUT)
            time.sleep(WAIT_AFTER_GOTO)
            title = page.title() or ""
            if "Static CDN Error" not in title:
                return
            # Wowhead 限流时返回可正常加载的 CDN 错误页，需等待后重试
            last_error = RuntimeError(f"Wowhead CDN 限流页: {url}")
            logger.warning("命中 Wowhead CDN 限流页，第 %d 次重试: %s", attempt + 1, url)
            time.sleep(10 * (attempt + 1))
        except PlaywrightError as exc:
            last_error = exc
            logger.warning("页面加载失败，第 %d 次重试: %s", attempt + 1, exc)
            time.sleep(2)
    raise WowheadSearchError(str(last_error) if last_error else f"无法打开页面: {url}")


def _parse_spell_page(
    page: Page,
    query: str,
    locale: str,
) -> dict[str, object]:
    """解析法术详情页，提取字段。"""
    body_text = page.inner_text("body")
    name = _safe_inner_text(page.locator("h1").first) or query
    spell_id = _extract_id_from_href(page.url, "spell")

    name_en = _extract_english_name(body_text)
    description = _extract_description(body_text)
    icon_name = _extract_icon_name(body_text)
    mount_id = _extract_mount_id(body_text)
    source = _extract_source(body_text)

    if locale == "en":
        description = _extract_description_en(body_text) or description
        icon_name = _extract_icon_name_en(body_text) or icon_name
        mount_id = _extract_mount_id_en(body_text) or mount_id
        source = _extract_source_en(body_text) or source
        name_en = name_en or name

    return {
        "name_zh": name if locale == "zh" else None,
        "name_en": name_en,
        "description": description,
        "icon_name": icon_name,
        "spell_id": spell_id,
        "mount_id": mount_id,
        "source": source,
    }


def _parse_item_page(page: Page, locale: str) -> dict[str, object]:
    """解析物品详情页，提取物品描述与风味文本。"""
    body_text = page.inner_text("body")

    item_description = _extract_item_description(body_text)
    flavor_text = _extract_flavor_text(body_text)

    if locale == "en":
        item_description = _extract_item_description_en(body_text) or item_description
        flavor_text = _extract_flavor_text_en(body_text) or flavor_text

    return {
        "item_description": item_description,
        "flavor_text": flavor_text,
    }


def _fetch_item_page(
    page: Page,
    item_id: int | None,
    expansion: str,
    locale: str,
) -> dict[str, object]:
    """根据 item_id 使用已有页面获取物品页面数据。"""
    result: dict[str, object] = {
        "item_description": None,
        "flavor_text": None,
    }
    if not item_id:
        return result

    url = f"https://www.wowhead.com{_item_path(expansion, locale)}{item_id}?locale={locale}"

    try:
        _goto_with_retry(page, url)
        result.update(_parse_item_page(page, locale))
    except (WowheadSearchError, PlaywrightError) as exc:
        logger.warning("获取物品页面失败: %s", exc)

    return result


def _new_browser_page() -> Page:
    """启动浏览器并返回新页面。"""
    p = sync_playwright().start()
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(
        viewport={"width": 1280, "height": 800},
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
    )
    # 将 browser 与 playwright 实例绑定到 page，便于关闭
    page._browser = browser  # type: ignore[attr-defined]
    page._playwright = p  # type: ignore[attr-defined]
    return page


def _close_browser_page(page: Page) -> None:
    """关闭浏览器与 playwright 实例。"""
    try:
        page._browser.close()  # type: ignore[attr-defined]
        page._playwright.stop()  # type: ignore[attr-defined]
    except PlaywrightError:
        pass


def _find_pet_npc_link(
    page: Page,
    query: str,
    prefixes: list[str],
) -> str | None:
    """在搜索结果页定位第一个宠物 NPC 链接。"""
    links = page.locator("a[href*='/npc=']").all()
    query_lower = query.lower()

    for link in links:
        href = link.get_attribute("href")
        if not href:
            continue
        # 搜索结果可能返回绝对/相对两种 URL，用子串匹配前缀
        if any(prefix in href for prefix in prefixes):
            text = (link.inner_text() or "").strip()
            if query_lower in text.lower():
                return href

    for link in links:
        href = link.get_attribute("href")
        if href and any(prefix in href for prefix in prefixes):
            return href

    return None
