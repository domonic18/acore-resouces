#!/usr/bin/env python3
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
3. 站立动画（animID=0）缺失的文件分两种处理：
   a. **有未被查找表引用的变体记录**（animID=0x10000+n）：把该记录提升为普通
      animID=0，并让查找表 slot0 指向它。变体记录本来不可达（客户端只比低
      16 位，而查找表里没有它的槽位），所以不损失任何动画 ID。
   b. **没有任何可复用记录**（steamtank 两条）：把动画表整体挪到文件尾，
      记录 0 改成站立动画（数据取自 animID=4 那条），0x130 组头因此独立成
      字段。查找表存的是记录下标，记录顺序不变就不用改。语料里 743 个文件
      就是这种「动画表不在 0x130、组头独立」的布局。

用法
====
    python3 tools/m2_repair_anim_stand.py --scan    # 只体检
    python3 tools/m2_repair_anim_stand.py --apply   # 就地修复（原件先备份）
"""

from __future__ import annotations

import argparse
import shutil
import struct
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOURCES_DIR = PROJECT_ROOT / "sources"
BACKUP_DIR = PROJECT_ROOT / "workspace" / "m2-repair-backup"

GLOBAL_FLAGS_OFFSET = 0x10
ANIM_COUNT_OFFSET = 0x1C
ANIM_TABLE_OFFSET = 0x20
LOOKUP_COUNT_OFFSET = 0x24
LOOKUP_TABLE_OFFSET = 0x28
TEX_GROUP_OFFSET = 0x8C  # 0x88 组（u16 数组）的 offset 字段
GROUP_HEADER_OFFSET = 0x130  # 0x130 组（u16 数组）的 count 字段
ANIM_RECORD_SIZE = 64

# 0x130 组的规范内容：count=2，数组为 [1,4]，紧挨在 0x88 组数组前面。
GROUP_COUNT = 2
GROUP_ARRAY = (1, 4)

# 需要补站立动画的文件 -> (记录下标, 该记录当前的 animID)
# 变体记录（animID=0x10000+n）低 16 位为 0，客户端会当成 animID 0，
# 但查找表里没有它的槽位，所以一直是不可达状态 —— 提升为普通 animID 0
# 不会让任何原本能查到的动画消失。
STAND_PROMOTION: dict[str, tuple[int, int]] = {
    "mounts/dragonfly蜜蜂坐骑/dragonfly/dragonflypet.m2": (19, 0x10000),
    "mounts/mechagonspidertank麦卡贡维和者/mechagonspidertank/mechagonspidertank.m2": (39, 0x10010),
    "mounts/wolfhawk狼鹰坐骑/wolfhawk/wolfhawk.m2": (4, 0x10000),
    "mounts/WarNightSaberMount勇猛卡多雷作战刃豹/WarNightSaberMount/warnightsabermount.m2": (14, 0x10000),
    "mounts/WarNightSaberMount勇猛卡多雷作战刃豹/WarNightSaberMount/warnightsabermountbasic.m2": (14, 0x10000),
    "mounts/mawexpansionflier扩张飞龙坐骑/mawexpansionflier/mawexpansionflier.m2": (4, 0x10000),
    "mounts/mawexpansionfliermount扩张飞龙缰绳/mawexpansionfliermount/mawexpansionfliermount.m2": (4, 0x10000),
}

# 没有可复用变体记录的文件：重建动画表并挪到文件尾，腾出 0x130 让组头独立。
# stand_from = 站立动画的数据取自哪条记录（该记录自身保留，记录下标不变）。
STAND_TABLE_REBUILD: dict[str, dict[str, int]] = {
    "mounts/steamtank公羊战车/steamtank/creature_6dw_darkiron_steamtankcustom.m2": {"stand_from": 1},
    "mounts/steamtank公羊战车/steamtank/creature_6dw_darkiron_steamtankcustom_noturret.m2": {"stand_from": 1},
}

# 只恢复组头、不补站立动画的已知文件。
# 坐骑 0074/0056 用的是车体模型（azeritewarmachinealliance.m2），这两条炮塔
# 模型没有任何资源引用；2026-11-25 实机调试时它们同样没有站立动画却没有崩，
# 说明客户端从不加载它们。
STAND_SKIP: dict[str, str] = {
    "mounts/azeritewarmachinealliance联盟狮虎战车/azeritewarmachinealliance/azeritewarmachinealliance_cannon.m2": "未登记模型，客户端从不加载",
    "mounts/azeritewarmachinehorde部落豪猪战车/azeritewarmachinehorde/azeritewarmachinehorde_cannon.m2": "未登记模型，客户端从不加载",
}


def u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


class M2:
    """MD20 v264 头部与动画表。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.data = path.read_bytes()
        self.global_flags = u32(self.data, GLOBAL_FLAGS_OFFSET)
        self.anim_count = u32(self.data, ANIM_COUNT_OFFSET)
        self.anim_offset = u32(self.data, ANIM_TABLE_OFFSET)
        self.lookup_count = u32(self.data, LOOKUP_COUNT_OFFSET)
        self.lookup_offset = u32(self.data, LOOKUP_TABLE_OFFSET)
        self.tex_group_offset = u32(self.data, TEX_GROUP_OFFSET)

    @property
    def key(self) -> str:
        return str(self.path.relative_to(SOURCES_DIR))

    def anim_id(self, index: int) -> int:
        return u32(self.data, self.anim_offset + index * ANIM_RECORD_SIZE)

    def set_anim_id(self, index: int, value: int) -> None:
        base = self.anim_offset + index * ANIM_RECORD_SIZE
        self.data = self.data[:base] + struct.pack("<I", value) + self.data[base + 4 :]

    def record_bytes(self, index: int) -> bytes:
        base = self.anim_offset + index * ANIM_RECORD_SIZE
        return self.data[base : base + ANIM_RECORD_SIZE]

    def set_anim_offset(self, offset: int) -> None:
        self.data = (
            self.data[:ANIM_TABLE_OFFSET]
            + struct.pack("<I", offset)
            + self.data[ANIM_TABLE_OFFSET + 4 :]
        )
        self.anim_offset = offset

    def lookup(self) -> list[int]:
        return [u16(self.data, self.lookup_offset + i * 2) for i in range(self.lookup_count)]

    def set_lookup(self, slot: int, record_index: int) -> None:
        offset = self.lookup_offset + slot * 2
        self.data = self.data[:offset] + struct.pack("<H", record_index) + self.data[offset + 2 :]

    def group_header(self) -> tuple[int, int]:
        return (
            u32(self.data, GROUP_HEADER_OFFSET),
            u32(self.data, GROUP_HEADER_OFFSET + 4),
        )

    def set_group_header(self, count: int, offset: int) -> None:
        base = GROUP_HEADER_OFFSET
        self.data = self.data[:base] + struct.pack("<II", count, offset) + self.data[base + 8 :]

    def expected_group(self) -> tuple[int, int]:
        """组头应有的值：count=2，数组紧挨在 0x88 组数组前面。"""
        return GROUP_COUNT, self.tex_group_offset - 2 * GROUP_COUNT

    def group_array(self) -> tuple[int, int]:
        offset = self.tex_group_offset - 2 * GROUP_COUNT
        return u16(self.data, offset), u16(self.data, offset + 2)

    def find_anim(self, target: int) -> int | None:
        """模拟客户端 0x832c48 的查找；找不到返回 None（客户端返回 0xFFFF）。"""
        if not self.lookup_count:
            # nLut==0 时客户端退回线性扫描 0x832c10
            for index in range(self.anim_count):
                if u16(self.data, self.anim_offset + index * ANIM_RECORD_SIZE) == target:
                    return index
            return None
        slot = target % self.lookup_count
        k = 0
        while True:
            index = u16(self.data, self.lookup_offset + slot * 2)
            if index == 0xFFFF:
                return None
            if u16(self.data, self.anim_offset + index * ANIM_RECORD_SIZE) == target:
                return index
            k += 1
            slot = (slot + k * k) % self.lookup_count

    def is_damaged_group(self) -> bool:
        """组头被旧工具改写（记录 0 与组头重叠的文件）。"""
        if not self.global_flags & 0x8:
            return False  # bit3 没开，客户端根本不解析 0x130 组
        if self.anim_offset != GROUP_HEADER_OFFSET:
            return False  # 组头是正常头字段，没被动过
        return self.group_header() != self.expected_group()

    def rebuild_table_with_stand(self, stand_from: int) -> None:
        """把动画表挪到文件尾，记录 0 换成站立动画。

        动画表起点在 0x130 时，0x130 组头与记录 0 是同一 8 字节，组头的 count
        就是记录 0 的 animID、offset 就是记录 0 的 anim ofs，两者没法分开。
        要让记录 0 成为站立动画，只能把动画表整体挪走，0x130 组头才独立成
        字段（语料里 743 个文件就是这种布局）。

        查找表存的是记录下标而非偏移，记录顺序保持不变就不用动查找表。
        原来占用记录 0 的那条是组头载体（animID=2、offset 指向组数组，不是真
        动画），重建后被站立动画取代。
        """
        records = [self.record_bytes(i) for i in range(self.anim_count)]
        stand = bytearray(records[stand_from])
        struct.pack_into("<I", stand, 0, 0)  # animID = 0
        table = bytes(stand) + b"".join(records[1:])
        self.data += b"\0" * (-len(self.data) % 16) + table
        self.set_anim_offset(len(self.data) - len(table))
        self.set_group_header(*self.expected_group())

    def has_stand(self) -> bool:
        return self.find_anim(0) is not None


def scan() -> list[M2]:
    files = []
    for path in sorted(SOURCES_DIR.rglob("*.m2")):
        data = path.read_bytes()
        if data[:4] != b"MD20" or len(data) < 0x140:
            continue
        m2 = M2(path)
        if m2.is_damaged_group() or not m2.has_stand():
            files.append(m2)
    return files


def report(m2: M2) -> list[str]:
    notes = []
    if m2.is_damaged_group():
        count, offset = m2.group_header()
        want_count, want_offset = m2.expected_group()
        notes.append(f"组头 ({count}, 0x{offset:X}) → ({want_count}, 0x{want_offset:X})")
    if not m2.has_stand():
        notes.append("找不到站立动画（animID=0）")
    return notes


def promote_stand(m2: M2, index: int, expect_anim_id: int) -> None:
    current = m2.anim_id(index)
    if current != expect_anim_id:
        raise ValueError(f"{m2.key} 记录 {index} 的 animID 是 {current}，预期 {expect_anim_id}")
    if index in m2.lookup():
        raise ValueError(f"{m2.key} 记录 {index} 被查找表引用，不能提升")
    m2.set_anim_id(index, 0)
    m2.set_lookup(0, index)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scan", action="store_true", help="只体检，不修改文件")
    mode.add_argument("--apply", action="store_true", help="就地修复")
    args = parser.parse_args()

    targets = scan()
    if not targets:
        print("组头与站立动画均正常，无需修复。")
        return 0

    backup_root = BACKUP_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
    problems = 0
    repaired = 0
    promoted = 0
    rebuilt = 0

    for m2 in targets:
        notes = report(m2)
        print(m2.key)
        for note in notes:
            print(f"    {note}")

        # 先在内存里恢复组头：站立动画的判定必须基于恢复后的状态
        # （当前损坏态下记录 0 的 animID 被写成 0，会把「找不到站立动画」掩盖掉）。
        group_restored = m2.is_damaged_group()
        if group_restored:
            want_count, want_offset = m2.expected_group()
            if m2.group_array() != GROUP_ARRAY:
                problems += 1
                print(f"    [组数组内容异常] {m2.group_array()}，预期 {GROUP_ARRAY}")
                continue
            m2.set_group_header(want_count, want_offset)

        plan = STAND_PROMOTION.get(m2.key)
        rebuild = STAND_TABLE_REBUILD.get(m2.key)
        if not m2.has_stand():
            if rebuild is not None:
                print(
                    f"    重建动画表到文件尾，记录 0 改为站立动画"
                    f"（数据取自记录 #{rebuild['stand_from']}）"
                )
                if args.apply:
                    m2.rebuild_table_with_stand(rebuild["stand_from"])
                    rebuilt += 1
            elif plan is None:
                reason = STAND_SKIP.get(m2.key)
                if reason:
                    print(f"    [已知跳过] {reason}，只恢复组头")
                else:
                    problems += 1
                    print("    [缺站立动画方案] 没有可复用的变体记录，保持原样")
            else:
                index, expect = plan
                print(f"    提升记录 #{index}（animID {expect} → 0）为站立动画，查找表 slot0 → #{index}")
                if args.apply:
                    try:
                        promote_stand(m2, plan[0], plan[1])
                    except ValueError as exc:
                        problems += 1
                        print(f"    [提升失败] {exc}")
                        continue
                    promoted += 1

        if not args.apply:
            continue

        backup = backup_root / m2.key
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(m2.path, backup)
        m2.path.write_bytes(m2.data)
        if group_restored:
            repaired += 1

    if args.apply:
        print(
            f"\n已恢复组头 {repaired} 个、提升站立动画 {promoted} 个、重建动画表 {rebuilt} 个；"
            f"原件备份在 {backup_root.relative_to(PROJECT_ROOT)}"
        )
    else:
        print(f"\n体检完成：{len(targets)} 个文件有问题，待处理项 {problems}。加 --apply 执行修复。")

    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
