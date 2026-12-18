"""repair-anim-stand 的扫描、修复与汇总。"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .constants import (
    DEFAULT_BACKUP_BASE,
    GROUP_ARRAY,
    MIN_M2_SIZE,
    PROJECT_ROOT,
    STAND_PROMOTION,
    STAND_SKIP,
    STAND_TABLE_REBUILD,
)
from .m2file import M2File, RepairStandError


def scan(root: Path) -> list[M2File]:
    """体检 root（单个 M2 文件或目录）下列出的需要修复的文件。"""
    if root.is_file():
        base = root.parent
        paths = [root]
    else:
        base = root
        paths = sorted(root.rglob("*.m2"))
    files = []
    for path in paths:
        data = path.read_bytes()
        if data[:4] != b"MD20" or len(data) < MIN_M2_SIZE:
            continue
        m2 = M2File(path, base)
        if m2.is_damaged_group() or not m2.has_stand():
            files.append(m2)
    return files


def describe(m2: M2File) -> list[str]:
    """列出文件当前的问题（组头损坏 / 缺站立动画）。"""
    notes = []
    if m2.is_damaged_group():
        count, offset = m2.group_header()
        want_count, want_offset = m2.expected_group()
        notes.append(f"组头 ({count}, 0x{offset:X}) → ({want_count}, 0x{want_offset:X})")
    if not m2.has_stand():
        notes.append("找不到站立动画（animID=0）")
    return notes


def promote_stand(m2: M2File, index: int, expect_anim_id: int) -> None:
    """把变体记录 index 提升为普通 animID=0，并让查找表 slot0 指向它。"""
    current = m2.anim_id(index)
    if current != expect_anim_id:
        raise RepairStandError(
            f"{m2.key} 记录 {index} 的 animID 是 {current}，预期 {expect_anim_id}"
        )
    if index in m2.lookup():
        raise RepairStandError(f"{m2.key} 记录 {index} 被查找表引用，不能提升")
    m2.set_anim_id(index, 0)
    m2.set_lookup(0, index)


@dataclass
class FileOutcome:
    """单个文件的体检/修复结果（尚未写盘）。"""

    key: str
    notes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    group_restored: bool = False
    promoted: bool = False
    rebuilt: bool = False
    should_write: bool = True


def repair_file(m2: M2File, *, apply: bool) -> FileOutcome:
    """在内存里体检并按 apply 执行修复，返回结果；写盘由 repair() 负责。"""
    outcome = FileOutcome(key=m2.key, notes=describe(m2))

    # 先在内存里恢复组头：站立动画的判定必须基于恢复后的状态
    # （当前损坏态下记录 0 的 animID 被写成 0，会把「找不到站立动画」掩盖掉）。
    if m2.is_damaged_group():
        want_count, want_offset = m2.expected_group()
        if m2.group_array() != GROUP_ARRAY:
            outcome.problems.append(f"[组数组内容异常] {m2.group_array()}，预期 {GROUP_ARRAY}")
            outcome.should_write = False
            return outcome
        outcome.group_restored = True
        m2.set_group_header(want_count, want_offset)

    plan = STAND_PROMOTION.get(m2.key)
    rebuild = STAND_TABLE_REBUILD.get(m2.key)
    if not m2.has_stand():
        if rebuild is not None:
            outcome.notes.append(
                f"重建动画表到文件尾，记录 0 改为站立动画（数据取自记录 #{rebuild['stand_from']}）"
            )
            if apply:
                m2.rebuild_table_with_stand(rebuild["stand_from"])
                outcome.rebuilt = True
        elif plan is None:
            reason = STAND_SKIP.get(m2.key)
            if reason:
                outcome.notes.append(f"[已知跳过] {reason}，只恢复组头")
            else:
                outcome.problems.append("[缺站立动画方案] 没有可复用的变体记录，保持原样")
        else:
            index, expect = plan
            outcome.notes.append(
                f"提升记录 #{index}（animID {expect} → 0）为站立动画，查找表 slot0 → #{index}"
            )
            if apply:
                try:
                    promote_stand(m2, index, expect)
                except RepairStandError as exc:
                    outcome.problems.append(f"[提升失败] {exc}")
                    outcome.should_write = False
                    return outcome
                outcome.promoted = True

    return outcome


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def repair(
    root: Path,
    *,
    apply: bool = False,
    backup_base: Path = DEFAULT_BACKUP_BASE,
) -> int:
    """体检（默认）或就地修复 root 下的问题 M2；返回 1 表示还有未解决项。"""
    targets = scan(root)
    if not targets:
        print("组头与站立动画均正常，无需修复。")
        return 0

    backup_root = backup_base / datetime.now().strftime("%Y%m%d_%H%M%S")
    problems = 0
    repaired = 0
    promoted = 0
    rebuilt = 0

    for m2 in targets:
        outcome = repair_file(m2, apply=apply)
        print(m2.key)
        for note in outcome.notes:
            print(f"    {note}")
        for problem in outcome.problems:
            print(f"    {problem}")
        problems += len(outcome.problems)

        if not apply or not outcome.should_write:
            continue

        backup = backup_root / outcome.key
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(m2.path, backup)
        m2.path.write_bytes(m2.data)
        if outcome.group_restored:
            repaired += 1
        if outcome.promoted:
            promoted += 1
        if outcome.rebuilt:
            rebuilt += 1

    if apply:
        print(
            f"\n已恢复组头 {repaired} 个、提升站立动画 {promoted} 个、重建动画表 {rebuilt} 个；"
            f"原件备份在 {_display_path(backup_root)}"
        )
    else:
        print(
            f"\n体检完成：{len(targets)} 个文件有问题，待处理项 {problems}。加 --apply 执行修复。"
        )

    return 1 if problems else 0
