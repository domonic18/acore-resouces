"""repair-anim-stand 的布局常量与已知文件表。"""

from __future__ import annotations

from pathlib import Path

from .. import layout as L

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_BACKUP_BASE = PROJECT_ROOT / "workspace" / "m2-repair-backup"

ANIM_TABLE_OFFSET = L.Header.ANIMATIONS + 4  # 0x20：动画表 offset 字段
LOOKUP_TABLE_OFFSET = L.Header.ANIM_LOOKUP + 4  # 0x28：查找表 offset 字段
TEX_GROUP_OFFSET = L.Header.TEX_UNIT_LOOKUP + 4  # 0x8C：0x88 组（u16 数组）的 offset 字段
GROUP_HEADER_OFFSET = L.Header.HEADER_SIZE  # 0x130：0x130 组（u16 数组）的 count 字段
MIN_M2_SIZE = L.Header.HEADER_SIZE + 0x10  # 至少要能读到 0x130 组头

GROUP_FLAG_BIT = 0x8  # globalFlags bit3：打开才解析 0x130 组

# 0x130 组的规范内容：count=2，数组为 [1,4]，紧挨在 0x88 组数组前面。
GROUP_COUNT = 2
GROUP_ARRAY = (1, 4)

# 需要补站立动画的文件 -> (记录下标, 该记录当前的 animID)
# 变体记录（animID=0x10000+n）低 16 位为 0，客户端会当成 animID 0，
# 但查找表里没有它的槽位，所以一直是不可达状态 —— 提升为普通 animID 0
# 不会让任何原本能查到的动画消失。
STAND_PROMOTION: dict[str, tuple[int, int]] = {
    "mounts/dragonfly蜜蜂坐骑/dragonfly/dragonflypet.m2": (19, 0x10000),
    "mounts/mechagonspidertank麦卡贡维和者/mechagonspidertank/mechagonspidertank.m2": (
        39,
        0x10010,
    ),
    "mounts/wolfhawk狼鹰坐骑/wolfhawk/wolfhawk.m2": (4, 0x10000),
    "mounts/WarNightSaberMount勇猛卡多雷作战刃豹/WarNightSaberMount/warnightsabermount.m2": (
        14,
        0x10000,
    ),
    "mounts/WarNightSaberMount勇猛卡多雷作战刃豹/WarNightSaberMount/warnightsabermountbasic.m2": (
        14,
        0x10000,
    ),
    "mounts/mawexpansionflier扩张飞龙坐骑/mawexpansionflier/mawexpansionflier.m2": (4, 0x10000),
    "mounts/mawexpansionfliermount扩张飞龙缰绳/mawexpansionfliermount/mawexpansionfliermount.m2": (
        4,
        0x10000,
    ),
}

# 没有可复用变体记录的文件：重建动画表并挪到文件尾，腾出 0x130 让组头独立。
# stand_from = 站立动画的数据取自哪条记录（该记录自身保留，记录下标不变）。
STAND_TABLE_REBUILD: dict[str, dict[str, int]] = {
    "mounts/steamtank公羊战车/steamtank/creature_6dw_darkiron_steamtankcustom.m2": {
        "stand_from": 1
    },
    "mounts/steamtank公羊战车/steamtank/creature_6dw_darkiron_steamtankcustom_noturret.m2": {
        "stand_from": 1
    },
}

# 只恢复组头、不补站立动画的已知文件。
# 坐骑 0074/0056 用的是车体模型（azeritewarmachinealliance.m2），这两条炮塔
# 模型没有任何资源引用；2026-11-25 实机调试时它们同样没有站立动画却没有崩，
# 说明客户端从不加载它们。
STAND_SKIP: dict[str, str] = {
    "mounts/azeritewarmachinealliance联盟狮虎战车/azeritewarmachinealliance/"
    "azeritewarmachinealliance_cannon.m2": "未登记模型，客户端从不加载",
    "mounts/azeritewarmachinehorde部落豪猪战车/azeritewarmachinehorde/"
    "azeritewarmachinehorde_cannon.m2": "未登记模型，客户端从不加载",
}
