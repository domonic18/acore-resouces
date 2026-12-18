"""Per-sequence rotation tracks for grafted bones.

Donor keyframes are retimed onto the host sequence table.

External host sequences (flags & 0x130 == 0, data lives in .anim files) get empty (0, 0) pairs.
Embedded ones get the donor sequence's keys copied verbatim (8B compressed quaternions), with
timestamps warped so that an integer number of donor cycles fits the host length near native speed.

Host sequences listed in ``half_cycles`` instead use the closed first half of the donor loop, so a
short host loop (e.g. a one-shot transition) flaps once instead of twice.
"""

from __future__ import annotations

import struct
from collections.abc import Collection, Mapping

from . import layout as L
from .graft_writer import Appender
from .layout import NONE

QUAT_SIZE = 8

# (id, variation, length_ms, external)
SequenceRow = tuple[int, int, int, bool]


class GraftAnimError(RuntimeError):
    """Donor/host animation data the graft tools cannot handle."""


def sequence_table(raw: bytes) -> list[SequenceRow]:
    """(id, variation, length_ms, external) for every sequence."""
    n, o = L.arr(raw, L.Header.ANIMATIONS)
    table: list[SequenceRow] = []
    for i in range(n):
        sid, var, length, _, flags = L.sequence_record(raw, o + L.STRIDE_ANIM * i)
        table.append((sid, var, length, L.is_external_sequence(flags)))
    return table


def donor_index(donor_seqs: list[SequenceRow], ref: int | str) -> int:
    """Sequence index for an animation id (int: first record with that id) or an "id:var" string."""
    want_id, want_var = (
        (int(ref), None)
        if isinstance(ref, int)
        else (int(ref.split(":")[0]), int(ref.split(":")[1]))
    )
    for i, (sid, var, _, _) in enumerate(donor_seqs):
        if sid == want_id and var == want_var:
            return i
    for i, (sid, _, _, _) in enumerate(donor_seqs):
        if sid == want_id:
            return i
    raise GraftAnimError(f"donor has no sequence {ref!r}")


def resolve_mapping(
    host_seqs: list[SequenceRow],
    donor_seqs: list[SequenceRow],
    anim_map: Mapping[int, int | str],
    default_anim: int | str,
) -> list[int | None]:
    """Donor sequence index per host sequence; None for external host sequences."""
    out: list[int | None] = []
    for sid, _, _, external in host_seqs:
        if external:
            out.append(None)
        else:
            out.append(donor_index(donor_seqs, anim_map.get(sid, default_anim)))
    return out


def read_block(raw: bytes, bone: int, seq_idx: int) -> tuple[int, list[int], list[bytes]]:
    """(count, times, 8B values) of one donor rotation block plus the track header checks."""
    _, ob = L.arr(raw, L.Header.BONES)
    interp, gseq, tn, to, vn, vo = struct.unpack_from(
        "<HHIIII", raw, ob + L.STRIDE_BONE * bone + L.BONE_TRACK_ROTATION
    )
    nseq = L.arr(raw, L.Header.ANIMATIONS)[0]
    if interp != 1 or gseq != NONE or tn != nseq or vn != nseq:
        raise GraftAnimError(
            f"donor bone {bone}: unsupported rotation track interp={interp} gseq={gseq} "
            f"ts={tn} vals={vn} (nseq={nseq})"
        )
    cnt, tofs = struct.unpack_from("<II", raw, to + 8 * seq_idx)
    if cnt == 0:
        return 0, [], []
    _, vofs = struct.unpack_from("<II", raw, vo + 8 * seq_idx)
    times = list(struct.unpack_from(f"<{cnt}I", raw, tofs))
    values = [raw[vofs + QUAT_SIZE * k : vofs + QUAT_SIZE * (k + 1)] for k in range(cnt)]
    return cnt, times, values


def retime(
    times: list[int], values: list[bytes], donor_len: int, host_len: int
) -> tuple[list[int], list[bytes]]:
    """Repeat the donor loop an integral number of times so the speed stays near native.

    The last key lands exactly at host_len.
    """
    if host_len <= 0 or not times:
        return [0], values[:1]
    cycles = max(1, round(host_len / donor_len)) if donor_len > 0 else 1
    cycle_len = host_len / cycles
    out_t: list[int] = []
    out_v: list[bytes] = []
    for c in range(cycles):
        for t, v in zip(times, values):
            nt = round(t * cycle_len / donor_len) + round(c * cycle_len)
            if nt >= host_len:
                continue
            nt = max(nt, out_t[-1] + 1) if out_t else nt
            out_t.append(nt)
            out_v.append(v)
    out_t.append(host_len)
    out_v.append(values[0] if times[-1] >= donor_len and values[-1] == values[0] else values[-1])
    return out_t, out_v


def half_cycle(
    times: list[int], values: list[bytes], donor_len: int
) -> tuple[list[int], list[bytes], int]:
    """Return the closed first half of a donor loop: keys before the midpoint plus a closing key.

    Returns (times, values, donor_len) unchanged when the loop is too short to halve.
    """
    mid = donor_len // 2
    if mid <= 0:
        return times, values, donor_len
    kept = [(t, v) for t, v in zip(times, values) if t < mid]
    return [t for t, _ in kept] + [mid], [v for _, v in kept] + [values[0]], mid


def build_rotation_track(  # noqa: PLR0913  # 逐轨道构建需要宿主/供体/序列表等参数显式传入
    ap: Appender,
    donor_raw: bytes,
    donor_bone: int,
    mapping: list[int | None],
    host_seqs: list[SequenceRow],
    half_cycles: Collection[int] = (),
) -> bytes:
    """Append key blocks + pair tables for one host bone; return its 20B rotation track header."""
    interp, gseq = 1, NONE
    ts_pairs: list[tuple[int, int]] = []
    val_pairs: list[tuple[int, int]] = []
    for host_seq, donor_idx in zip(host_seqs, mapping):
        if donor_idx is None:
            ts_pairs.append((0, 0))
            val_pairs.append((0, 0))
            continue
        cnt, times, values = read_block(donor_raw, donor_bone, donor_idx)
        if cnt == 0:
            ts_pairs.append((0, 0))
            val_pairs.append((0, 0))
            continue
        donor_len = sequence_len(donor_raw, donor_idx)
        if host_seq[0] in half_cycles:
            times, values, donor_len = half_cycle(times, values, donor_len)
        new_t, new_v = retime(times, values, donor_len, host_seq[2])
        ofs = ap.add(struct.pack(f"<{len(new_t)}I", *new_t) + b"".join(new_v))
        ts_pairs.append((len(new_t), ofs))
        val_pairs.append((len(new_t), ofs + 4 * len(new_t)))
    n = len(host_seqs)
    ts_ofs = ap.add(b"".join(struct.pack("<II", c, o) for c, o in ts_pairs))
    val_ofs = ap.add(b"".join(struct.pack("<II", c, o) for c, o in val_pairs))
    return struct.pack("<HHIIII", interp, gseq, n, ts_ofs, n, val_ofs)


def sequence_len(raw: bytes, seq_idx: int) -> int:
    """返回指定序列记录的时长（毫秒）。"""
    _, o = L.arr(raw, L.Header.ANIMATIONS)
    return L.u32(raw, o + L.STRIDE_ANIM * seq_idx + L.ANIM_LENGTH)


def apply_bone_animation(  # noqa: PLR0913  # 公共入口参数由 spec 与调用方直接指定
    ap: Appender,
    donor_raw: bytes,
    bone_map: dict[int, int],
    anim_map: Mapping[int, int | str],
    default_anim: int | str,
    half_cycles: Collection[int] = (),
) -> dict[str, object]:
    """Write rotation tracks for every grafted bone.

    The BONES table of ap.buf must already be relocated.

    Args:
        ap: Appender holding the rewritten host M2.
        donor_raw: donor M2 bytes the keyframes come from.
        bone_map: donor bone index -> host bone index.
        anim_map: host sequence id -> donor animation id ("id:var" allowed).
        default_anim: donor animation id for embedded host sequences missing from anim_map.
        half_cycles: host sequence ids that use the closed first half of the donor loop.

    Returns:
        Summary of the sequences and bones written.
    """
    host_seqs = sequence_table(bytes(ap.buf))
    donor_seqs = sequence_table(donor_raw)
    mapping = resolve_mapping(host_seqs, donor_seqs, anim_map, default_anim)
    half = set(half_cycles)
    _, ob = L.arr(bytes(ap.buf), L.Header.BONES)
    for donor_bone, host_bone in bone_map.items():
        track = build_rotation_track(ap, donor_raw, donor_bone, mapping, host_seqs, half)
        base = ob + L.STRIDE_BONE * host_bone + L.BONE_TRACK_ROTATION
        ap.buf[base : base + L.STRIDE_TRACK] = track
    used = sorted({m for m in mapping if m is not None})
    return {
        "host_sequences": len(host_seqs),
        "external": sum(1 for m in mapping if m is None),
        "donor_sequences_used": [(i, donor_seqs[i][0], donor_seqs[i][2]) for i in used],
        "bones": len(bone_map),
        "half_cycles": [
            sid for (sid, _, _, _), m in zip(host_seqs, mapping) if m is not None and sid in half
        ],
    }
