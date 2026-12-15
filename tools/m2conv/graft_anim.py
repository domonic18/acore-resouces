"""Per-sequence rotation tracks for grafted bones: donor keyframes retimed onto the host sequence table.

External host sequences (flags & 0x130 == 0, data lives in .anim files) get empty (0, 0) pairs.
Embedded ones get the donor sequence's keys copied verbatim (8B compressed quaternions), with
timestamps warped so that an integer number of donor cycles fits the host length near native speed.
"""
from __future__ import annotations

import struct

from . import layout as L
from .graft_writer import Appender

STRIDE_SEQ = 64
FLAG_EXTERNAL = 0x130
QUAT_SIZE = 8
NONE = 0xFFFF


def sequence_table(raw: bytes) -> list[tuple[int, int, int, bool]]:
    """(id, variation, length_ms, external) for every sequence."""
    n, o = L.arr(raw, L.Header.ANIMATIONS)
    table = []
    for i in range(n):
        sid, var = struct.unpack_from("<HH", raw, o + STRIDE_SEQ * i)
        length = struct.unpack_from("<I", raw, o + STRIDE_SEQ * i + 4)[0]
        flags = struct.unpack_from("<I", raw, o + STRIDE_SEQ * i + 0xC)[0]
        table.append((sid, var, length, flags & FLAG_EXTERNAL == 0))
    return table


def donor_index(donor_seqs: list[tuple[int, int, int, bool]], ref: int | str) -> int:
    """Sequence index for an animation id (int, variation 0 preferred) or an "id:var" string."""
    want_id, want_var = (int(ref), None) if isinstance(ref, int) else (int(ref.split(":")[0]), int(ref.split(":")[1]))
    for i, (sid, var, _, _) in enumerate(donor_seqs):
        if sid == want_id and var == want_var:
            return i
    for i, (sid, _, _, _) in enumerate(donor_seqs):
        if sid == want_id:
            return i
    raise SystemExit(f"donor has no sequence {ref!r}")


def resolve_mapping(host_seqs, donor_seqs, anim_map: dict[int, int | str], default_anim: int | str) -> list[int | None]:
    """Donor sequence index per host sequence; None for external host sequences."""
    out = []
    for sid, _, _, external in host_seqs:
        if external:
            out.append(None)
        else:
            out.append(donor_index(donor_seqs, anim_map.get(sid, default_anim)))
    return out


def read_block(raw: bytes, bone: int, seq_idx: int) -> tuple[int, list[int], list[bytes]]:
    """(count, times, 8B values) of one donor rotation block plus the track header checks."""
    _, ob = L.arr(raw, L.Header.BONES)
    interp, gseq, tn, to, vn, vo = struct.unpack_from("<HHIIII", raw, ob + L.STRIDE_BONE * bone + L.BONE_TRACK_ROTATION)
    nseq = L.arr(raw, L.Header.ANIMATIONS)[0]
    if interp != 1 or gseq != NONE or tn != nseq or vn != nseq:
        raise SystemExit(f"donor bone {bone}: unsupported rotation track interp={interp} gseq={gseq} ts={tn} vals={vn} (nseq={nseq})")
    cnt, tofs = struct.unpack_from("<II", raw, to + 8 * seq_idx)
    if cnt == 0:
        return 0, [], []
    _, vofs = struct.unpack_from("<II", raw, vo + 8 * seq_idx)
    times = list(struct.unpack_from(f"<{cnt}I", raw, tofs))
    values = [raw[vofs + QUAT_SIZE * k:vofs + QUAT_SIZE * (k + 1)] for k in range(cnt)]
    return cnt, times, values


def retime(times: list[int], values: list[bytes], donor_len: int, host_len: int) -> tuple[list[int], list[bytes]]:
    """Repeat the donor loop an integral number of times so the speed stays near native; end exactly at host_len."""
    if host_len <= 0 or not times:
        return [0], values[:1]
    cycles = max(1, round(host_len / donor_len)) if donor_len > 0 else 1
    cycle_len = host_len / cycles
    out_t, out_v = [], []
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


def build_rotation_track(ap: Appender, donor_raw: bytes, donor_bone: int, mapping: list[int | None], host_seqs) -> bytes:
    """Append key blocks + pair tables for one host bone and return its 20B rotation track header."""
    interp, gseq = 1, NONE
    ts_pairs, val_pairs = [], []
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
        new_t, new_v = retime(times, values, donor_len, host_seq[2])
        ofs = ap.add(struct.pack(f"<{len(new_t)}I", *new_t) + b"".join(new_v))
        ts_pairs.append((len(new_t), ofs))
        val_pairs.append((len(new_t), ofs + 4 * len(new_t)))
    n = len(host_seqs)
    ts_ofs = ap.add(b"".join(struct.pack("<II", c, o) for c, o in ts_pairs))
    val_ofs = ap.add(b"".join(struct.pack("<II", c, o) for c, o in val_pairs))
    return struct.pack("<HHIIII", interp, gseq, n, ts_ofs, n, val_ofs)


def sequence_len(raw: bytes, seq_idx: int) -> int:
    n, o = L.arr(raw, L.Header.ANIMATIONS)
    return struct.unpack_from("<I", raw, o + STRIDE_SEQ * seq_idx + 4)[0]


def apply_bone_animation(ap: Appender, donor_raw: bytes, bone_map: dict[int, int], anim_map: dict[int, int | str], default_anim: int | str) -> dict:
    """Write rotation tracks for every grafted bone in the (already relocated) BONES table of ap.buf."""
    host_seqs = sequence_table(bytes(ap.buf))
    donor_seqs = sequence_table(donor_raw)
    mapping = resolve_mapping(host_seqs, donor_seqs, anim_map, default_anim)
    _, ob = L.arr(bytes(ap.buf), L.Header.BONES)
    for donor_bone, host_bone in bone_map.items():
        track = build_rotation_track(ap, donor_raw, donor_bone, mapping, host_seqs)
        base = ob + L.STRIDE_BONE * host_bone + L.BONE_TRACK_ROTATION
        ap.buf[base:base + L.STRIDE_TRACK] = track
    used = sorted(set(m for m in mapping if m is not None))
    return {"host_sequences": len(host_seqs), "external": sum(1 for m in mapping if m is None),
            "donor_sequences_used": [(i, donor_seqs[i][0], donor_seqs[i][2]) for i in used],
            "bones": len(bone_map)}
