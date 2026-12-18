"""把不可达的宿主序列改作 Fly* 动画；重新嫁接扇翅轨道。

扇翅轨道围绕被改作的序列重新嫁接。

用法：PYTHONPATH=tools python3 -m m2conv.flyseq spec.json
       PYTHONPATH=tools python3 -m m2conv.cli flyseq spec.json
Spec 键：
  host_m2, donor_m2, [backup], [out_m2]
  bone_map {donor_bone: host_bone}           需要重建旋转轨道的嫁接骨骼
  default_anim                               不在 anim_map 中的内嵌序列所用供体 id
  anim_map {host_id: donor_id}               每个宿主序列 id 对应的供体 id（含被改作的 id）
  half_cycles [host_id, ...]                 使用供体循环闭合前半段（短宿主循环）
  repurpose [{idx, id, src, [len], [speed]}]
      宿主序列 `idx` 变为动画 `id`，主体克隆自序列 `src`
      （[len] 覆盖克隆长度，例如一次性过渡；[speed] 覆盖 moveSpeed ——
       客户端按 unitSpeed/moveSpeed 缩放播放速度，因此 Fly* 必须像暴雪那样携带 0）

就地编辑：序列记录、被改作索引处的每个按序列 pair 表项
（骨骼 / 颜色 / 贴图权重 / 挂点 / 事件 / 任何看起来是 per-sequence 的扫描项）、
ANIM_LOOKUP（var==0 记录，id % nLut，二次探测 —— 精确复现暴雪的表）。
追加：嫁接骨骼的新旋转关键帧块 + pair 表。
"""

from __future__ import annotations

import argparse
import json
import shutil
import struct
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from . import layout as L
from .graft_anim import GraftAnimError, apply_bone_animation
from .graft_writer import Appender
from .layout import NONE

STRIDE_EVENT = 36  # id[4] unk bone pos[3f] interp u16 gseq u16 times(count, ofs)
# Events carry a bare times pair table (count == nseq) here, not a 20B track header.
EVENT_TIMES_OFFSET = 28
# Records that may hold per-sequence pair tables: (header field, record stride, report label).
# Strides are corpus values (particle records are 476B here, which the M2 header does not state).
RECORD_TABLES: tuple[tuple[int, int, str], ...] = (
    (L.Header.COLORS, 40, "colors"),
    (L.Header.TEXTURE_WEIGHTS, 20, "texweights"),
    (L.Header.TEXTURE_TRANSFORMS, 40, "textransforms"),
    (L.Header.ATTACHMENTS, 40, "attachments"),
    (L.Header.CAMERAS, 112, "cameras"),
    (L.Header.LIGHTS, 48, "lights"),
    (L.Header.RIBBONS, 128, "ribbons"),
    (L.Header.PARTICLES, 476, "particles"),
)


class FlyseqError(RuntimeError):
    """Fly* 改作无法处理的 spec 或宿主数据。"""


class Repurpose(TypedDict):
    """一个宿主序列槽位改成另一个动画 id。"""

    idx: int
    id: int
    src: int
    len: int | None
    speed: float | None


@dataclass
class FlySpec:
    """Fly* 序列改用 spec（输入输出路径、骨映射、anim_map 与 repurpose 列表）。"""

    host_m2: Path
    donor_m2: Path
    bone_map: dict[int, int]
    default_anim: int
    anim_map: dict[int, int]
    half_cycles: list[int]
    repurpose: list[Repurpose]
    backup: Path | None = None
    out_m2: Path | None = None

    @classmethod
    def load(cls, path: Path) -> FlySpec:
        """从 JSON 文件读取并构造 FlySpec。"""
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            host_m2=Path(d["host_m2"]),
            donor_m2=Path(d["donor_m2"]),
            bone_map={int(k): int(v) for k, v in d["bone_map"].items()},
            default_anim=int(d["default_anim"]),
            anim_map={int(k): int(v) for k, v in d.get("anim_map", {}).items()},
            half_cycles=[int(x) for x in d.get("half_cycles", [])],
            repurpose=[
                Repurpose(
                    idx=int(e["idx"]),
                    id=int(e["id"]),
                    src=int(e["src"]),
                    len=int(e["len"]) if e.get("len") is not None else None,
                    speed=float(e["speed"]) if e.get("speed") is not None else None,
                )
                for e in d["repurpose"]
            ],
            backup=Path(d["backup"]) if d.get("backup") else None,
            out_m2=Path(d["out_m2"]) if d.get("out_m2") else None,
        )


def valid_pairs(raw: bytes, ofs: int, nseq: int) -> bool:
    """判断 `ofs` 处的 (count, offset) 对是否描述 `nseq` 个范围内的块。"""
    if ofs + 8 * nseq > len(raw):
        return False
    for j in range(nseq):
        cnt, sub = struct.unpack_from("<II", raw, ofs + 8 * j)
        if cnt and (sub == 0 or sub + 4 * cnt > len(raw)):
            return False
    return True


def per_seq_track_offsets(raw: bytes, base: int, size: int, nseq: int) -> list[int]:
    """返回记录窗口内每个按序列轨道头所在的偏移。

    携带时间和值两份按序列 pair 表的 20B 轨道头即为合法。
    """
    out: list[int] = []
    for k in range(0, size - L.STRIDE_TRACK + 1, 4):
        _interp, gseq, tn, to, vn, vo = struct.unpack_from("<HHIIII", raw, base + k)
        if (
            tn == nseq
            and vn == nseq
            and gseq == NONE
            and valid_pairs(raw, to, nseq)
            and valid_pairs(raw, vo, nseq)
        ):
            out.append(k)
    return out


def repurpose_records(buf: bytearray, entries: list[Repurpose]) -> None:
    """就地改写被改作的序列记录。

    字段：id / variation / chain / length / moveSpeed。
    """
    _, o = L.arr(bytes(buf), L.Header.ANIMATIONS)
    for e in entries:
        src = bytes(
            buf[o + L.STRIDE_ANIM * e["src"] : o + L.STRIDE_ANIM * e["src"] + L.STRIDE_ANIM]
        )
        rec = bytearray(src)
        own_tail = struct.unpack_from("<H", buf, o + L.STRIDE_ANIM * e["idx"] + 0x3E)[0]
        struct.pack_into("<HH", rec, 0, e["id"], 0)
        struct.pack_into(
            "<I", rec, 0x10, 32767
        )  # single-record chain (variationNext=-1) gets full weight
        struct.pack_into("<h", rec, 0x3C, -1)
        struct.pack_into("<H", rec, 0x3E, own_tail)
        if e["len"] is not None:
            struct.pack_into("<I", rec, 4, e["len"])
        if e["speed"] is not None:
            struct.pack_into("<f", rec, 8, e["speed"])
        buf[o + L.STRIDE_ANIM * e["idx"] : o + L.STRIDE_ANIM * e["idx"] + L.STRIDE_ANIM] = rec


def _copy_entry_pairs(buf: bytearray, raw: bytes, entries: list[Repurpose], table_ofs: int) -> None:
    """把每个 repurpose 条目在 table_ofs 处的 8B (count, ofs) pair 从 src 槽位拷到 idx 槽位。"""
    for e in entries:
        src = table_ofs + 8 * e["src"]
        dst = table_ofs + 8 * e["idx"]
        buf[dst : dst + 8] = raw[src : src + 8]


def _copy_bone_pair_tables(raw: bytes, nseq: int, copy: Callable[[int, str], None]) -> None:
    """调用 copy 克隆所有显式骨骼轨道的逐序列 pair 表。"""
    # bones: explicit tracks
    nb, ob = L.arr(raw, L.Header.BONES)
    for b in range(nb):
        for off in (L.BONE_TRACK_TRANSLATION, L.BONE_TRACK_ROTATION, L.BONE_TRACK_SCALE):
            _interp, gseq, tn, to, vn, vo = struct.unpack_from(
                "<HHIIII", raw, ob + L.STRIDE_BONE * b + off
            )
            if tn == nseq and vn == nseq and gseq == NONE:
                copy(to, "bone_ts_tables")
                copy(vo, "bone_val_tables")


def _copy_record_pair_tables(raw: bytes, nseq: int, copy: Callable[[int, str], None]) -> None:
    """调用 copy 克隆 RECORD_TABLES 各记录类型内扫描到的逐序列 pair 表。"""
    # colors / texture weights / texture transforms / attachments / cameras / lights /
    # ribbons / particles
    for hdr, stride, label in RECORD_TABLES:
        n, o = L.arr(raw, hdr)
        if not n or not o:
            continue
        for i in range(n):
            for k in per_seq_track_offsets(raw, o + stride * i, stride, nseq):
                _interp, _gseq, _tn, to, _vn, vo = struct.unpack_from(
                    "<HHIIII", raw, o + stride * i + k
                )
                copy(to, f"{label}_ts_tables")
                copy(vo, f"{label}_val_tables")


def _copy_event_pair_tables(raw: bytes, nseq: int, copy: Callable[[int, str], None]) -> None:
    """调用 copy 克隆事件记录裸 times pair 表（20B 轨道头之前的那张表）。"""
    # events: bare times pair table, not a 20B track header
    n, o = L.arr(raw, L.Header.EVENTS)
    if not n or not o:
        return
    for i in range(n):
        cnt, tofs = struct.unpack_from("<II", raw, o + STRIDE_EVENT * i + EVENT_TIMES_OFFSET)
        if cnt != nseq or not valid_pairs(raw, tofs, nseq):
            raise FlyseqError(f"event {i}: unexpected times table (count={cnt}, ofs={tofs:#x})")
        copy(tofs, "event_tables")


def copy_pair_entries(buf: bytearray, entries: list[Repurpose]) -> dict[str, int]:
    """把每条 repurpose 的逐序列 pair 表条目从源槽位克隆到目标槽位。"""
    raw = bytes(buf)
    nseq = L.arr(raw, L.Header.ANIMATIONS)[0]
    report: dict[str, int] = {}

    def copy(table_ofs: int, key: str) -> None:
        _copy_entry_pairs(buf, raw, entries, table_ofs)
        report[key] = report.get(key, 0) + len(entries)

    _copy_bone_pair_tables(raw, nseq, copy)
    _copy_record_pair_tables(raw, nseq, copy)
    _copy_event_pair_tables(raw, nseq, copy)
    return report


def rebuild_lookup(buf: bytearray) -> dict[str, int]:
    """按客户端探测方式改写 ANIM_LOOKUP。

    探测：id % nLut，二次探测，仅 var==0。
    """
    raw = bytes(buf)
    n, o = L.arr(raw, L.Header.ANIMATIONS)
    nl, ol = L.arr(raw, L.Header.ANIM_LOOKUP)
    table = [NONE] * nl
    inserted = 0
    for i in range(n):
        sid, var = struct.unpack_from("<HH", raw, o + L.STRIDE_ANIM * i)
        if var != 0:
            continue
        slot = sid % nl
        k = 1
        while table[slot] != NONE:
            slot = (slot + k * k) % nl
            k += 1
            if k > nl:
                raise FlyseqError("lookup table full")
        table[slot] = i
        inserted += 1
    struct.pack_into(f"<{nl}H", buf, ol, *table)
    return {"n_lut": nl, "inserted": inserted}


def run(spec: FlySpec) -> dict[str, object]:
    """把 spec 应用到宿主 M2 并返回可 JSON 序列化的报告。"""
    raw = spec.host_m2.read_bytes()
    donor_raw = spec.donor_m2.read_bytes()
    if spec.backup:
        if spec.backup.exists():
            raise FlyseqError(
                f"备份已存在，拒绝覆盖：{spec.backup}。"
                "重跑会二次改写宿主——确认要重做请先删除或改名该备份。"
            )
        shutil.copy2(spec.host_m2, spec.backup)
    buf = bytearray(raw)
    _, o = L.arr(raw, L.Header.ANIMATIONS)
    before = {
        e["idx"]: struct.unpack_from("<HH", raw, o + L.STRIDE_ANIM * e["idx"])
        for e in spec.repurpose
    }
    repurpose_records(buf, spec.repurpose)
    copied = copy_pair_entries(buf, spec.repurpose)
    lookup = rebuild_lookup(buf)
    ap = Appender(bytes(buf))
    anim = apply_bone_animation(
        ap, donor_raw, spec.bone_map, spec.anim_map, spec.default_anim, half_cycles=spec.half_cycles
    )
    out = spec.out_m2 or spec.host_m2
    out.write_bytes(bytes(ap.buf))
    after = {
        e["idx"]: struct.unpack_from("<HH", bytes(ap.buf), o + L.STRIDE_ANIM * e["idx"])
        for e in spec.repurpose
    }
    return {
        "m2": str(out),
        "size_before": len(raw),
        "size_after": len(ap.buf),
        "repurposed": [
            {
                "idx": e["idx"],
                "from": before[e["idx"]],
                "to": after[e["idx"]],
                "body_from": e["src"],
            }
            for e in spec.repurpose
        ],
        "pair_entries_copied": copied,
        "lookup": lookup,
        "animation": anim,
    }


def main(argv: list[str] | None = None) -> int:
    """命令行入口：解析参数并执行 Fly* 序列改用，返回退出码。"""
    parser = argparse.ArgumentParser(
        prog="m2conv.flyseq",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("spec", type=Path, help="flyseq spec JSON")
    args = parser.parse_args(argv)
    try:
        report = run(FlySpec.load(args.spec))
    except (FlyseqError, GraftAnimError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
