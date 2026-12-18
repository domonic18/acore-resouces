"""Wowhead 页面文本提取函数。"""

from __future__ import annotations

import re


def _extract_english_name(body_text: str) -> str | None:
    """从页面文本中提取 '英语：English Name'。"""
    match = re.search(r"英语：\s*([^\n]+)", body_text)
    if match:
        return match.group(1).strip()
    return None


def _extract_description(body_text: str) -> str | None:
    """从中文页面文本中提取坐骑描述。"""
    match = re.search(r"使用：\s*([^\n]+)", body_text)
    if match:
        return match.group(1).strip()

    match = re.search(r"(召唤或解散[^\n]+)", body_text)
    if match:
        return match.group(1).strip()

    return None


def _extract_description_en(body_text: str) -> str | None:
    """从英文页面文本中提取坐骑描述。"""
    match = re.search(r"Use:\s*([^\n]+)", body_text)
    if match:
        return match.group(1).strip()

    match = re.search(r"(Teaches you how to summon and dismiss[^\n]+)", body_text)
    if match:
        return match.group(1).strip()

    return None


def _extract_icon_name(body_text: str) -> str | None:
    """从中文页面文本中提取 '图标：icon_name'。"""
    match = re.search(r"图标：\s*([^\n\s]+)", body_text)
    if match:
        return match.group(1).strip()
    return None


def _extract_icon_name_en(body_text: str) -> str | None:
    """从英文页面文本中提取 'Icon: icon_name'。"""
    match = re.search(r"Icon:\s*([^\n\s]+)", body_text)
    if match:
        return match.group(1).strip()
    return None


def _extract_mount_id(body_text: str) -> int | None:
    """从中文页面文本中提取 '坐骑 ID：{id}'。"""
    match = re.search(r"坐骑 ID：\s*(\d+)", body_text)
    if match:
        return int(match.group(1))
    return None


def _extract_mount_id_en(body_text: str) -> int | None:
    """从英文页面文本中提取 'Mount ID: {id}'。"""
    match = re.search(r"Mount ID:\s*(\d+)", body_text)
    if match:
        return int(match.group(1))
    return None


def _extract_source(body_text: str) -> str | None:
    """从中文页面文本中提取掉落/来源信息。"""
    match = re.search(r"掉落于：\s*([^\n]+)", body_text)
    if match:
        return match.group(1).strip()
    match = re.search(r"来源：\s*([^\n]+)", body_text)
    if match:
        return match.group(1).strip()
    return None


def _extract_source_en(body_text: str) -> str | None:
    """从英文页面文本中提取掉落/来源信息。"""
    match = re.search(r"Dropped by:\s*([^\n]+)", body_text)
    if match:
        return match.group(1).strip()
    match = re.search(r"Source:\s*([^\n]+)", body_text)
    if match:
        return match.group(1).strip()
    return None


def _extract_item_description(body_text: str) -> str | None:
    """从中文物品页面文本中提取使用描述。"""
    match = re.search(r"使用[:：]\s*(.+?)(?=\n需要|\n掉落|\n来源|$)", body_text, re.DOTALL)
    if match:
        return re.sub(r"\s+", " ", match.group(1).strip())
    return None


def _extract_item_description_en(body_text: str) -> str | None:
    """从英文物品页面文本中提取使用描述。"""
    match = re.search(r"Use:\s*(.+?)(?=\nRequires|\nDropped by|\nSource|$)", body_text, re.DOTALL)
    if match:
        return re.sub(r"\s+", " ", match.group(1).strip())
    return None


_PATCH_BANNER_PATTERN = re.compile(r"增加于|Added in patch")


def _extract_flavor_text(body_text: str) -> str | None:
    """从页面文本中提取引号包裹的风味文本（含中文）。

    跳过补丁横幅行（如 `增加于 4.2 "[Rage of the Firelands]"`），此类引文
    是页面侧栏信息而非物品风味文本。
    """
    for line in body_text.splitlines():
        if _PATCH_BANNER_PATTERN.search(line):
            continue
        for match in re.finditer(r'"([^"]{10,})"', line):
            text = match.group(1)
            if re.search(r"[一-鿿]", text):
                return text.strip()
    return None


def _extract_flavor_text_en(body_text: str) -> str | None:
    """从页面文本中提取引号包裹的风味文本（英文）。"""
    for line in body_text.splitlines():
        if _PATCH_BANNER_PATTERN.search(line):
            continue
        for match in re.finditer(r'"([^"]{20,})"', line):
            text = match.group(1)
            if re.search(r"[a-zA-Z]", text):
                return text.strip()
    return None


_NPC_TYPE_CN_PATTERN = re.compile(
    r"(?:类型|种类)[:：]\s*(野兽|龙类|恶魔|元素|巨人|亡灵|人形生物|人形|小动物|机械|未指定)"
)
_NPC_TYPE_INTRO_PATTERN = re.compile(
    r"是[^。\n]{0,16}?(野兽|龙类|恶魔|元素|巨人|亡灵|人形生物|小动物|机械|未指定)"
)
_NPC_TYPE_EN_TO_CN = {
    "Humanoid": "人形生物",
    "Beast": "野兽",
    "Dragonkin": "龙类",
    "Demon": "恶魔",
    "Elemental": "元素",
    "Giant": "巨人",
    "Undead": "亡灵",
    "Critter": "小动物",
    "Mechanical": "机械",
    "Not specified": "未指定",
}


def _normalize_creature_type_cn(value: str) -> str:
    """页面措辞 '人形' 归一为词表值 '人形生物'。"""
    return "人形生物" if value == "人形" else value


def _extract_creature_type(body_text: str) -> str | None:
    """从中文 NPC 页面文本提取生物类型（映射到 NPC_TYPES 词表值）。"""
    match = _NPC_TYPE_CN_PATTERN.search(body_text)
    if match:
        return _normalize_creature_type_cn(match.group(1))

    match = _NPC_TYPE_INTRO_PATTERN.search(body_text)
    if match:
        return _normalize_creature_type_cn(match.group(1))
    return None


def _extract_creature_type_en(body_text: str) -> str | None:
    """从英文 NPC 页面文本提取生物类型，返回中文词表值。"""
    types = "|".join(_NPC_TYPE_EN_TO_CN)
    match = re.search(rf"Type[:：]\s*({types})", body_text, re.IGNORECASE)
    if match:
        return _NPC_TYPE_EN_TO_CN.get(match.group(1).title())

    match = re.search(rf"is a level[^.\n]{{0,40}}?({types})", body_text, re.IGNORECASE)
    if match:
        return _NPC_TYPE_EN_TO_CN.get(match.group(1).title())
    return None


def _clean_npc_display_name(raw: str) -> str:
    """清洗 NPC h1 装饰：去掉头衔 `<...>` 与未翻译方括号标记。"""
    text = re.sub(r"<[^>]*>", "", raw)
    return text.replace("[", "").replace("]", "").strip()
