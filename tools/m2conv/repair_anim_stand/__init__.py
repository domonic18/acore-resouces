"""修复 M2 的 0x130 组头，并补齐缺失的站立动画（animID=0）。

背景
====
2026-11-28 的 tools/m2_repair_anim_dummy.py 误把 MD20 的 0x130/0x134 组头
当成「哑记录」改写，破坏了 29 个 M2。

组头与动画记录 0 的前 8 字节重叠：当动画表从 0x130 开始时，组头就住在
记录 0 里 —— 组头的 count 就是记录 0 的 animID，offset 就是记录 0 的
anim ofs。所以「animID=2 且 ofs 指向文件尾」正是**正常的组头**，不是损坏。

客户端行为（3.3.5a Wow.exe 反汇编）
================================
* 0x83ca02 ``testb $0x8,0x10(%esi)``：globalFlags bit3 打开时才解析 0x130 组；
  解析器 0x835df0 在 count==0 时把 offset 字段写成 0（NULL 指针）。
* 0x836980 blend：0x836a38 取 0x134(edi) 得到组基址，0x836a41 用它索引 u16
  数组 → count==0 时空指针解引用崩溃。
* 0x832c48 动画查找：slot = target % nLut；lookup[slot] 是记录下标；比较的是
  ``movzwl (record+idx*64)`` —— **只比 animID 的低 16 位**；查不到返回 0xFFFF，
  0x832cf0 随后读记录[0xFFFF] 越界崩溃。nLut 非 0 时只走这条哈希路径。

修复
====
1. 组头恢复为 (count=2, offset=0x88 组偏移-4)。该 u16 数组内容恒为 [1,4]，
   位于 0x88 组数组正前方，旧工具没有动过它。
2. 站立动画（animID=0）缺失的文件分两种处理：
   a. **有未被查找表引用的变体记录**（animID=0x10000+n）：把该记录提升为普通
      animID=0，并让查找表 slot0 指向它。变体记录本来不可达（客户端只比低
      16 位，而查找表里没有它的槽位），所以不损失任何动画 ID。
   b. **没有任何可复用记录**（steamtank 两条）：把动画表整体挪到文件尾，
      记录 0 改成站立动画（数据取自 animID=4 那条），0x130 组头因此独立成
      字段。查找表存的是记录下标，记录顺序不变就不用改。语料里 743 个文件
      就是这种「动画表不在 0x130、组头独立」的布局。

用法
====
    PYTHONPATH=tools python3 -m m2conv repair-anim-stand sources          # 只体检
    PYTHONPATH=tools python3 -m m2conv repair-anim-stand sources --apply  # 就地修复（原件先备份）
"""

from __future__ import annotations

from .constants import (
    DEFAULT_BACKUP_BASE,
    PROJECT_ROOT,
    STAND_PROMOTION,
    STAND_SKIP,
    STAND_TABLE_REBUILD,
)
from .m2file import M2File, RepairStandError
from .runner import FileOutcome, describe, promote_stand, repair, repair_file, scan

__all__ = [
    "DEFAULT_BACKUP_BASE",
    "PROJECT_ROOT",
    "STAND_PROMOTION",
    "STAND_SKIP",
    "STAND_TABLE_REBUILD",
    "FileOutcome",
    "M2File",
    "RepairStandError",
    "describe",
    "promote_stand",
    "repair",
    "repair_file",
    "scan",
]
