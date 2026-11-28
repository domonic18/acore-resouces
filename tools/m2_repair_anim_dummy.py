#!/usr/bin/env python3
"""修复 M2 动画记录被改写为「哑记录」造成的客户端崩溃。

损坏形态：动画记录表第 0 条被改写成 (animID=2, ofs=文件尾, len=<原值>, count=<原值>)。
ofs 指向文件尾之外，客户端按「count != 0 → 内嵌动画」在 ofs 处读 M2Anim 头，立刻越界。

修复方式：把该条的 animID 与 ofs 恢复成有效值，len / count 保持原样（未被破坏）。
目标 animID 由 animLookup 反查得到，目标 ofs 取自本文件内其它记录已使用的内嵌动画偏移。

用法：
    python3 tools/m2_repair_anim_dummy.py --scan     # 只体检，不改文件
    python3 tools/m2_repair_anim_dummy.py --apply    # 就地修复（原件备份到 workspace/）
"""

from __future__ import annotations

import argparse
import shutil
import struct
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOURCES_DIR = PROJECT_ROOT / "sources"
BACKUP_DIR = PROJECT_ROOT / "workspace" / "m2-repair-backup"

# 相对 sources/ 的路径 -> 站姿/目标动画的 ofs。
# 每条都经过至少两项独立证据确认（见记忆 project_mount_crash_stand_anim.md）：
#   - 同模型完好副本逐条对齐
#   - 同「站姿家族 animID 签名」的健康文件，其站姿 ofs 全部一致
#   - 语料 (animID, count) 指纹
REPAIR_TABLE: dict[str, int] = {
    # 站姿类：哑记录就是站姿记录（animLookup[0] 指向它）
    "mounts/dragonfly蜜蜂坐骑/dragonfly/dragonflypet.m2": 1667,
    "mounts/mechagonspidertank麦卡贡维和者/mechagonspidertank/mechagonspidertank.m2": 4000,
    "mounts/wolfhawk狼鹰坐骑/wolfhawk/wolfhawk.m2": 2000,
    "mounts/WarNightSaberMount勇猛卡多雷作战刃豹/WarNightSaberMount/warnightsabermount.m2": 2000,
    "mounts/WarNightSaberMount勇猛卡多雷作战刃豹/WarNightSaberMount/warnightsabermountbasic.m2": 2000,
    "mounts/mawexpansionflier扩张飞龙坐骑/mawexpansionflier/mawexpansionflier.m2": 2000,
    "mounts/mawexpansionfliermount扩张飞龙缰绳/mawexpansionfliermount/mawexpansionfliermount.m2": 2000,
    "mounts/azeritewarmachinealliance联盟狮虎战车/azeritewarmachinealliance/azeritewarmachinealliance_cannon.m2": 3000,
    "mounts/azeritewarmachinehorde部落豪猪战车/azeritewarmachinehorde/azeritewarmachinehorde_cannon.m2": 3000,
    "mounts/steamtank公羊战车/steamtank/creature_6dw_darkiron_steamtankcustom.m2": 7867,
    "mounts/steamtank公羊战车/steamtank/creature_6dw_darkiron_steamtankcustom_noturret.m2": 7867,
    # 非站姿类：哑记录被 animLookup 的其它 animID 引用
    "mounts/Hippogryph2失落已久的角鹰兽/Hippogryph2/hippogryph2.m2": 1000,
    "mounts/Hippogryph2失落已久的角鹰兽/Hippogryph2/hippogryph2mount.m2": 1000,
    "mounts/Hippogryph_Arcane魔羽角鹰兽/Hippogryph_Arcane/hippogryph_arcane.m2": 1000,
    "mounts/Hippogryph_Arcane魔羽角鹰兽/Hippogryph_Arcane/hippogryph_arcanemount.m2": 1000,
    "mounts/dressedhorse海鬃骏马/dressedhorse/dressedhorse.m2": 1000,
    "mounts/elitegryphon重装狮鹫/elitegryphon/elitegryphon.m2": 1000,
    "mounts/facelessmount拍浪水母1/facelessmount/facelessmount2.m2": 1000,
    "mounts/hippogryphmountnightelf角鹰兽坐骑/hippogryphmountnightelf/hippogryphmountnightelf.m2": 1500,
    "mounts/horse2ardenwealdmount迅捷厄蹄马/horse2ardenwealdmount/horse2ardenwealdmount.m2": 1000,
    "mounts/horse2ardenweald褐马坐骑/horse2ardenweald/horse2ardenweald.m2": 1000,
    "mounts/horse2bastionmount白马缰绳/horse2bastionmount/horse2bastionmount.m2": 1000,
    "mounts/horse2bastion白马坐骑/horse2bastion/horse2bastion.m2": 1000,
    "mounts/vicioushordeclefthoof勇猛的作战裂蹄牛/vicioushordeclefthoof/vicioushordeclefthoof.m2": 1000,
    "mounts/wolfhawkpet狼形鹰爪坐骑/wolfhawkpet/wolfhawkpet.m2": 1000,
    "npcs/mummypet木乃伊NPC/mummypet/mummypet.m2": 1000,
    "npcs/scourgewarrior中剑骷髅NPC/scourgewarrior/scourgewarrior.m2": 2000,
    "pets/smallgargoyle小石像鬼宠物/smallgargoyle/smallgargoyle.m2": 1000,
    "pets/succubus2魅魔宠物/succubus2/succubus2.m2": 1000,
}

ANIM_COUNT_OFFSET = 0x1C
ANIM_TABLE_OFFSET = 0x20
LOOKUP_COUNT_OFFSET = 0x24
LOOKUP_TABLE_OFFSET = 0x28
ANIM_RECORD_SIZE = 64


def _u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


class M2AnimTable:
    """M2 头部动画记录表（MD20 v263/v264）。"""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.size = len(data)
        self.anim_count = _u32(data, ANIM_COUNT_OFFSET)
        self.anim_offset = _u32(data, ANIM_TABLE_OFFSET)
        self.lookup_count = _u32(data, LOOKUP_COUNT_OFFSET)
        self.lookup_offset = _u32(data, LOOKUP_TABLE_OFFSET)

    def record_offset(self, index: int) -> int:
        return self.anim_offset + index * ANIM_RECORD_SIZE

    def record(self, index: int) -> tuple[int, int, float, int]:
        base = self.record_offset(index)
        return (
            _u32(self.data, base),
            _u32(self.data, base + 4),
            struct.unpack_from("<f", self.data, base + 8)[0],
            _u32(self.data, base + 12),
        )

    def lookup(self) -> list[int]:
        return [_u16(self.data, self.lookup_offset + i * 2) for i in range(self.lookup_count)]

    def embedded_offsets(self) -> set[int]:
        """本文件里被真实记录使用的内嵌动画偏移（count != 0 且在文件内）。"""
        return {
            ofs
            for _, ofs, _, count in (self.record(i) for i in range(self.anim_count))
            if count != 0 and ofs < self.size - 16
        }


def find_dummy_records(table: M2AnimTable) -> list[int]:
    """返回被改写为哑记录（animID=2 且 ofs 越界）的记录下标。"""
    return [
        index
        for index in range(table.anim_count)
        if table.record(index)[0] == 2 and table.record(index)[1] >= table.size - 16
    ]


def target_anim_id(table: M2AnimTable, index: int) -> int | None:
    """animLookup 中指向该记录的 animID。"""
    for anim_id, record_index in enumerate(table.lookup()):
        if record_index == index:
            return anim_id
    return None


def relative_key(path: Path) -> str:
    return str(path.relative_to(SOURCES_DIR))


def collect() -> list[tuple[Path, M2AnimTable, list[int]]]:
    hits = []
    for path in sorted(SOURCES_DIR.rglob("*.m2")):
        data = path.read_bytes()
        if data[:4] != b"MD20" or len(data) < 0x130:
            continue
        table = M2AnimTable(data)
        if table.anim_offset + table.anim_count * ANIM_RECORD_SIZE > len(data):
            continue
        dummy = find_dummy_records(table)
        if dummy:
            hits.append((path, table, dummy))
    return hits


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scan", action="store_true", help="只体检，不修改文件")
    mode.add_argument("--apply", action="store_true", help="就地修复")
    args = parser.parse_args()

    hits = collect()
    if not hits:
        print("未发现哑记录，无需修复。")
        return 0

    backup_root = BACKUP_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
    problems = 0
    repaired = 0

    for path, table, dummy in hits:
        key = relative_key(path)
        target_ofs = REPAIR_TABLE.get(key)
        if target_ofs is None:
            problems += 1
            print(f"[缺修复值] {key}")
            continue
        if target_ofs not in table.embedded_offsets():
            problems += 1
            print(f"[目标偏移不在本文件内] {key} ofs={target_ofs}")
            continue

        for index in dummy:
            anim_id, ofs, length, count = table.record(index)
            want_anim_id = target_anim_id(table, index)
            if want_anim_id is None:
                problems += 1
                print(f"[animLookup 无引用] {key} 记录 {index}")
                continue

            print(f"{key}")
            print(
                f"    哑记录 #{index}: animID={anim_id} ofs={ofs} len={length} count={count}"
                f"  ->  animID={want_anim_id} ofs={target_ofs}（len/count 不变）"
            )

            if not args.apply:
                continue

            backup = backup_root / key
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            with path.open("r+b") as handle:
                base = table.record_offset(index)
                handle.seek(base)
                handle.write(struct.pack("<I", want_anim_id))
                handle.seek(base + 4)
                handle.write(struct.pack("<I", target_ofs))
            repaired += 1

    if args.apply:
        print(f"\n已修复 {repaired} 条哑记录；原件备份在 {backup_root.relative_to(PROJECT_ROOT)}")
    else:
        print(f"\n体检完成：{len(hits)} 个文件含哑记录，问题 {problems} 项。加 --apply 执行修复。")

    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
