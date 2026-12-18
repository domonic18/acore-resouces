"""m2conv CLI — probe / to-m2i / apply / diff / selftest / flyseq / repair-anim-stand.

Run (repo root or anywhere):
    PYTHONPATH=<repo>/tools python3 -m m2conv <command> ...
Pure stdlib, no venv needed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .apply import apply_m2i
from .flyseq import FlyseqError, FlySpec
from .flyseq import run as run_flyseq
from .graft_anim import GraftAnimError
from .m2i import read_m2i
from .model import read_m2
from .repair_anim_stand import DEFAULT_BACKUP_BASE
from .repair_anim_stand import repair as repair_anim_stand
from .to_m2i import m2_to_m2i


def cmd_probe(args: argparse.Namespace) -> None:
    """打印 M2 与 00.skin 的结构摘要，指定 --json 时附带 JSON 输出。"""
    model = read_m2(args.m2)
    skin = model.skin
    print(f"M2: {args.m2}")
    print(f"  name={model.name!r} version={model.version}")
    print(
        f"  bones={len(model.bones)} vertices={len(model.vertices)} "
        f"attachments={len(model.attachments)} materials={len(model.materials)} "
        f"textures={len(model.textures)}"
    )
    print(
        f"  skin: vertices={len(skin.vertices)} indices={len(skin.indices)} "
        f"submeshes={len(skin.submeshes)} batches={len(skin.batches)} "
        f"bone_count_max={skin.bone_count_max}"
    )
    for s in skin.submeshes:
        print(
            f"    sub[{s.skin_section_id}] level={s.level} "
            f"v=[{s.vertex_start}..{s.vertex_start + s.vertex_count}) "
            f"i=[{s.index_start}..{s.index_start + s.index_count}) "
            f"bones={s.bone_count}"
        )
    print("  attachments:")
    for a in model.attachments:
        print(
            f"    [{a.record_index}] id={a.id} bone={a.bone} "
            f"pos=({a.pos[0]:.4f},{a.pos[1]:.4f},{a.pos[2]:.4f})"
        )
    print("  textures:")
    for t in model.textures:
        print(f"    type={t.type} flags={t.flags:#x} name={t.name!r}")
    if args.json:
        data = {
            "name": model.name,
            "bones": len(model.bones),
            "vertices": len(model.vertices),
            "attachments": [
                {"index": a.record_index, "id": a.id, "bone": a.bone, "pos": list(a.pos)}
                for a in model.attachments
            ],
            "submeshes": [
                {
                    "id": s.skin_section_id,
                    "level": s.level,
                    "vertex_start": s.vertex_start,
                    "vertex_count": s.vertex_count,
                    "index_start": s.index_start,
                    "index_count": s.index_count,
                }
                for s in skin.submeshes
            ],
        }
        print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_to_m2i(args: argparse.Namespace) -> None:
    """把 M2 与 00.skin 转换为 m2i 8.1 文件并打印统计。"""
    f, warnings = m2_to_m2i(args.m2, args.out)
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    print(
        f"wrote {args.out}: {len(f.meshes)} meshes, {len(f.bones)} bones, "
        f"{len(f.attachments)} attachments"
    )


def cmd_apply(args: argparse.Namespace) -> None:
    """把编辑后的 m2i 合并回 M2（原地修补）并打印报告。"""
    report = apply_m2i(args.m2, args.m2i)
    print(f"applied {args.m2i} -> {args.m2}")
    print(f"  vertices: {report.patched_vertices} patched ({report.moved_vertices} moved)")
    print(f"  bones: {report.patched_bones} patched ({report.moved_bones} moved)")
    print(
        f"  attachments: {report.patched_attachments} patched"
        + (" [table rebuilt]" if report.rebuilt_attachments else "")
    )
    for w in report.warnings:
        print(f"warning: {w}", file=sys.stderr)


def cmd_diff(args: argparse.Namespace) -> int:
    """对比两个 M2 的顶点、骨骼与挂点差异并打印变更计数，返回退出码。"""
    a = read_m2(args.m2_a)
    b = read_m2(args.m2_b)
    changes = 0
    if (
        len(a.vertices) != len(b.vertices)
        or len(a.bones) != len(b.bones)
        or len(a.attachments) != len(b.attachments)
    ):
        print("table sizes differ; not a valid apply-pair")
        return 1
    for i, (va, vb) in enumerate(zip(a.vertices, b.vertices)):
        if va.pos != vb.pos or va.weights != vb.weights or va.bone_indices != vb.bone_indices:
            changes += 1
            if changes <= args.limit:
                print(
                    f"  vertex[{i}]: pos {va.pos} -> {vb.pos} "
                    f"rig {va.weights}/{va.bone_indices} -> {vb.weights}/{vb.bone_indices}"
                )
    print(f"  vertices changed: {changes}")
    bone_changes = 0
    for ba, bb in zip(a.bones, b.bones):
        if ba.pivot != bb.pivot or ba.parent != bb.parent or ba.flags != bb.flags:
            bone_changes += 1
            if bone_changes <= args.limit:
                print(f"  bone[{ba.index}]: pivot {ba.pivot} -> {bb.pivot}")
    print(f"  bones changed: {bone_changes}")
    att_changes = 0
    for aa, ab in zip(a.attachments, b.attachments):
        if aa.id != ab.id or aa.bone != ab.bone or aa.pos != ab.pos:
            att_changes += 1
            print(
                f"  attachment[{aa.record_index}] id={aa.id}: "
                f"bone {aa.bone}->{ab.bone} pos {aa.pos} -> {ab.pos}"
            )
    print(f"  attachments changed: {att_changes}")
    return 0


def cmd_selftest(  # noqa: C901, PLR0912  # 往返校验逐段对比，保持单函数报告顺序
    args: argparse.Namespace,
) -> int:
    """Roundtrip identity check: M2 -> m2i -> read back, compare logically."""
    f, warnings = m2_to_m2i(args.m2, args.out)
    g = read_m2i(args.out)
    problems = []
    if len(g.meshes) != len(f.meshes):
        problems.append("mesh count differs after write/read")
    for ma, mb in zip(f.meshes, g.meshes):
        if len(ma.vertices) != len(mb.vertices) or len(ma.triangles) != len(mb.triangles):
            problems.append(f"mesh {ma.id}: counts differ")
            continue
        for va, vb in zip(ma.vertices, mb.vertices):
            if va.pos != vb.pos or va.tex != vb.tex or va.bones != vb.bones:
                problems.append(f"mesh {ma.id}: vertex data differs")
                break
    if len(g.bones) != len(f.bones):
        problems.append("bone count differs")
    else:
        for ba, bb in zip(f.bones, g.bones):
            if (
                ba.index != bb.index
                or ba.position != bb.position
                or ba.flags != bb.flags
                or ba.unknown0 != bb.unknown0
                or ba.unknown1 != bb.unknown1
            ):
                problems.append(f"bone {ba.index}: fields differ")
    if len(g.attachments) != len(f.attachments):
        problems.append("attachment count differs")
    else:
        for aa, ab in zip(f.attachments, g.attachments):
            if aa.id != ab.id or aa.parent != ab.parent or aa.position != ab.position:
                problems.append(f"attachment {aa.id}: fields differ")
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    if problems:
        for p in problems:
            print(f"FAIL {p}")
        return 1
    print(
        f"selftest OK: {args.m2} -> {args.out} (meshes={len(g.meshes)} "
        f"bones={len(g.bones)} attachments={len(g.attachments)})"
    )
    return 0


def cmd_flyseq(args: argparse.Namespace) -> int:
    """Repurpose unreachable host sequences as Fly* and re-graft the wing tracks around them."""
    try:
        report = run_flyseq(FlySpec.load(args.spec))
    except (FlyseqError, GraftAnimError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def cmd_repair_anim_stand(args: argparse.Namespace) -> int:
    """Scan/fix 0x130 group headers and missing stand animations (animID=0)."""
    return repair_anim_stand(
        args.path,
        apply=args.apply,
        backup_base=args.backup_dir or DEFAULT_BACKUP_BASE,
    )


def main(argv: list[str] | None = None) -> int:
    """解析命令行参数并分发到对应子命令处理器，返回退出码。"""
    ap = argparse.ArgumentParser(prog="m2conv", description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("probe", help="dump M2/00.skin structural summary")
    p.add_argument("m2", type=Path)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_probe)

    p = sub.add_parser("to-m2i", help="convert M2 + 00.skin -> m2i 8.1")
    p.add_argument("m2", type=Path)
    p.add_argument("out", type=Path)
    p.set_defaults(func=cmd_to_m2i)

    p = sub.add_parser("apply", help="merge an edited m2i back into the M2 (in place)")
    p.add_argument("m2", type=Path)
    p.add_argument("m2i", type=Path)
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("diff", help="structural diff of two M2 files")
    p.add_argument("m2_a", type=Path)
    p.add_argument("m2_b", type=Path)
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser("selftest", help="write m2i and verify read-back identity")
    p.add_argument("m2", type=Path)
    p.add_argument("out", type=Path)
    p.set_defaults(func=cmd_selftest)

    p = sub.add_parser("flyseq", help="repurpose unreachable host sequences as Fly* (spec-driven)")
    p.add_argument("spec", type=Path)
    p.set_defaults(func=cmd_flyseq)

    p = sub.add_parser(
        "repair-anim-stand",
        help="scan/fix 0x130 group headers and missing stand animations (animID=0)",
    )
    p.add_argument("path", type=Path, help="M2 file or directory to scan")
    p.add_argument(
        "--apply",
        action="store_true",
        help="repair in place (backs up originals first)",
    )
    p.add_argument(
        "--backup-dir",
        type=Path,
        default=None,
        help="backup base directory (default: workspace/m2-repair-backup)",
    )
    p.set_defaults(func=cmd_repair_anim_stand)

    args = ap.parse_args(argv)
    result: int | None = args.func(args)
    return result or 0


if __name__ == "__main__":
    sys.exit(main())
