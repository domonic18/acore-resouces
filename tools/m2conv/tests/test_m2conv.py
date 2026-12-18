"""m2conv tests: unit (synthetic m2i roundtrip) + integration (real mount file).

Run:
    python3 tools/m2conv/tests/test_m2conv.py          (direct)
    python3 -m pytest tools/m2conv/tests -q            (pytest)
"""

import contextlib
import dataclasses
import io
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from m2conv import layout as L  # noqa: E402
from m2conv import repair_anim_stand as RS  # noqa: E402
from m2conv.apply import ApplyError, apply_m2i  # noqa: E402
from m2conv.apply_match import match_vertices  # noqa: E402
from m2conv.cli import main as cli_main  # noqa: E402
from m2conv.flyseq import (  # noqa: E402
    FlyseqError,
    FlySpec,
    Repurpose,
    copy_pair_entries,
    rebuild_lookup,
    repurpose_records,
)
from m2conv.flyseq import run as run_flyseq  # noqa: E402
from m2conv.graft import GraftSpec  # noqa: E402
from m2conv.graft import run as run_graft  # noqa: E402
from m2conv.graft_anim import (  # noqa: E402
    GraftAnimError,
    apply_bone_animation,
    build_rotation_track,
    donor_index,
    half_cycle,
    read_block,
    retime,
    sequence_table,
)
from m2conv.graft_skin import SkinTables, submesh_fields  # noqa: E402
from m2conv.graft_writer import Appender  # noqa: E402
from m2conv.m2i import (  # noqa: E402
    M2IAttachment,
    M2IBone,
    M2IFile,
    M2IMesh,
    M2IVertex,
    read_m2i,
    write_m2i,
)
from m2conv.model import read_m2  # noqa: E402
from m2conv.to_m2i import m2_to_m2i  # noqa: E402

REAL_M2 = REPO_ROOT / "sources/mounts/Saber2秘魔刃豹/Saber2/Saber2Mount.m2"
REAL_FLYSEQ_SPEC = (
    REPO_ROOT / "sources/mounts/SIBERIANTIGERGOD狮子2/SIBERIANTIGERGOD/siberiantigergod.flyseq.json"
)


def _copy_pair(dest_dir, stem="copy"):
    """Copy the M2 and its 00.skin into dest_dir; returns the copied m2 path."""
    skin_src = REAL_M2.with_name(REAL_M2.stem + "00.skin")
    copy = dest_dir / f"{stem}.m2"
    copy.write_bytes(REAL_M2.read_bytes())
    (dest_dir / f"{stem}00.skin").write_bytes(skin_src.read_bytes())
    return copy


def _sample_m2i():
    f = M2IFile()
    v = M2IVertex(
        pos=(1.5, -2.25, 3.0),
        weights=(255, 0, 0, 0),
        bones=(7, 0, 0, 0),
        normal=(0.0, 0.0, 1.0),
        tex=(0.25, 0.75),
        tex2=(0.0, 0.0),
    )
    mesh = M2IMesh(
        id=0,
        description="sub0",
        material_override=-1,
        shader_id=32768,
        blend_mode=1,
        render_flags=0x15,
        texture_types=[0, 11, -1, -1],
        texture_names=["creature\\wolf\\wolf.blp", "", "", ""],
        original_mesh_index=0,
        level=0,
        vertices=[v],
        triangles=[(0, 0, 0)],
    )
    f.meshes.append(mesh)
    f.bones.append(
        M2IBone(
            index=0,
            parent=-1,
            position=(0.5, 0.25, 1.0),
            has_data=True,
            flags=0x200,
            submesh_id=0,
            unknown0=0xABCD,
            unknown1=0x1234,
        )
    )
    f.attachments.append(
        M2IAttachment(
            id=0,
            parent=0,
            position=(-0.5, 0.0, 1.25),
            scale=1.0,
        )
    )
    return f


class M2IRoundtripTest(unittest.TestCase):
    def test_write_read_identity(self):
        f = _sample_m2i()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.m2i"
            write_m2i(f, p)
            g = read_m2i(p)
        self.assertEqual(len(g.meshes), 1)
        m = g.meshes[0]
        self.assertEqual(m.id, 0)
        self.assertEqual(m.description, "sub0")
        self.assertEqual(m.shader_id, 32768)
        self.assertEqual(m.blend_mode, 1)
        self.assertEqual(m.render_flags, 0x15)
        self.assertEqual(m.texture_types, [0, 11, -1, -1])
        self.assertEqual(m.texture_names[0], "creature\\wolf\\wolf.blp")
        self.assertEqual(len(m.vertices), 1)
        v = m.vertices[0]
        self.assertEqual(v.pos, (1.5, -2.25, 3.0))
        self.assertEqual(v.weights, (255, 0, 0, 0))
        self.assertEqual(v.bones, (7, 0, 0, 0))
        self.assertEqual(v.tex, (0.25, 0.75))
        self.assertEqual(len(g.bones), 1)
        b = g.bones[0]
        self.assertEqual((b.index, b.parent), (0, -1))
        self.assertEqual(b.position, (0.5, 0.25, 1.0))
        self.assertEqual(b.flags, 0x200)
        self.assertEqual(b.unknown0, 0xABCD)
        self.assertEqual(b.unknown1, 0x1234)
        self.assertEqual(len(g.attachments), 1)
        a = g.attachments[0]
        self.assertEqual(a.id, 0)
        self.assertEqual(a.parent, 0)
        self.assertEqual(a.position, (-0.5, 0.0, 1.25))
        self.assertEqual(a.scale, 1.0)

    def test_header_bytes(self):
        f = _sample_m2i()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.m2i"
            write_m2i(f, p)
            raw = p.read_bytes()
        self.assertEqual(raw[:4], b"M2I0")
        self.assertEqual(struct.unpack_from("<HH", raw, 4), (8, 1))


class MatchVerticesTest(unittest.TestCase):
    @staticmethod
    def _v(pos, tex=(0.0, 0.0), bones=(0, 0, 0, 0), weights=(255, 0, 0, 0)):
        return M2IVertex(
            pos=pos, weights=weights, bones=bones, normal=(0, 0, 1), tex=tex, tex2=(0.0, 0.0)
        )

    def test_exact_positions(self):
        orig = [self._v((0, 0, 0)), self._v((1, 0, 0))]
        m2i = [self._v((1, 0, 0)), self._v((0, 0, 0))]
        self.assertEqual(match_vertices(orig, m2i, 0), {0: 1, 1: 0})

    def test_signature_breaks_position_ties(self):
        orig = [self._v((0, 0, 0), tex=(0.1, 0.2)), self._v((0, 0, 0), tex=(0.3, 0.4))]
        m2i = [self._v((0, 0, 0), tex=(0.3, 0.4)), self._v((0, 0, 0), tex=(0.1, 0.2))]
        self.assertEqual(match_vertices(orig, m2i, 0), {0: 1, 1: 0})

    def test_nearest_fallback(self):
        orig = [self._v((0, 0, 0)), self._v((1, 0, 0))]
        m2i = [self._v((0.99, 0, 0)), self._v((-0.01, 0, 0))]
        self.assertEqual(match_vertices(orig, m2i, 0), {0: 1, 1: 0})

    def test_count_change_refused(self):
        orig = [self._v((0, 0, 0))]
        m2i = [self._v((0, 0, 0)), self._v((1, 0, 0))]
        with self.assertRaises(ApplyError):
            match_vertices(orig, m2i, 0)

    def test_dedupe_rig_conflict_refused(self):
        orig = [self._v((0, 0, 0), bones=(1, 0, 0, 0)), self._v((0, 0, 0), bones=(2, 0, 0, 0))]
        m2i = [self._v((0, 0, 0), bones=(1, 0, 0, 0)), self._v((0, 0, 0), bones=(1, 0, 0, 0))]
        with self.assertRaises(ApplyError):
            match_vertices(orig, m2i, 0)


@unittest.skipUnless(REAL_M2.exists(), "real mount corpus not present")
class RealFileTest(unittest.TestCase):
    def test_to_m2i_and_readback(self):
        m2_to_m2i(REAL_M2, "/tmp/m2conv_test.m2i")
        g = read_m2i("/tmp/m2conv_test.m2i")
        model = read_m2(REAL_M2)
        self.assertEqual(len(g.meshes), len(model.skin.submeshes))
        self.assertEqual(len(g.bones), len(model.bones))
        self.assertEqual(len(g.attachments), len(model.attachments))
        total_verts = sum(len(m.vertices) for m in g.meshes)
        skin_verts = sum(s.vertex_count for s in model.skin.submeshes)
        self.assertEqual(total_verts, skin_verts)

    def test_apply_noop_is_identity(self):
        with tempfile.TemporaryDirectory() as td:
            copy = _copy_pair(Path(td))
            m2_to_m2i(copy, "/tmp/m2conv_test_apply.m2i")
            report = apply_m2i(copy, "/tmp/m2conv_test_apply.m2i")
            self.assertEqual(report.patched_vertices, 0)
            self.assertEqual(report.patched_bones, 0)
            self.assertEqual(report.patched_attachments, 0)
            self.assertFalse(report.rebuilt_attachments)
            # byte-identical to the untouched original
            self.assertEqual(copy.read_bytes(), REAL_M2.read_bytes())

    def test_apply_attachment_move_in_place(self):
        with tempfile.TemporaryDirectory() as td:
            copy = _copy_pair(Path(td))
            f, _ = m2_to_m2i(copy, "/tmp/m2conv_test_att.m2i")
            f.attachments[0].position = (2.0, 3.0, 4.0)
            write_m2i(f, "/tmp/m2conv_test_att.m2i")
            report = apply_m2i(copy, "/tmp/m2conv_test_att.m2i")
            self.assertEqual(report.patched_attachments, 1)
            self.assertFalse(report.rebuilt_attachments)
            model = read_m2(copy)
            a = next(x for x in model.attachments if x.id == f.attachments[0].id)
            for x, y in zip(a.pos, (2.0, 3.0, 4.0)):
                self.assertAlmostEqual(x, y, places=6)

    def test_apply_attachment_add_rebuilds_table(self):
        with tempfile.TemporaryDirectory() as td:
            copy = _copy_pair(Path(td))
            f, _ = m2_to_m2i(copy, "/tmp/m2conv_test_add.m2i")
            new_id = max(a.id for a in f.attachments) + 1
            f.attachments.append(
                M2IAttachment(
                    id=new_id,
                    parent=f.attachments[0].parent,
                    position=(1.0, 2.0, 3.0),
                    scale=1.0,
                )
            )
            write_m2i(f, "/tmp/m2conv_test_add.m2i")
            report = apply_m2i(copy, "/tmp/m2conv_test_add.m2i")
            self.assertTrue(report.rebuilt_attachments)
            model = read_m2(copy)
            ids = {a.id for a in model.attachments}
            self.assertIn(new_id, ids)
            # lookup table: every present id resolves to a record, absent ids hole out
            n_lut, o_lut = L.arr(model.raw, L.Header.ATTACHMENT_LOOKUP)
            self.assertEqual(n_lut, new_id + 1)
            for i in range(n_lut):
                idx = L.u16(model.raw, o_lut + 2 * i)
                self.assertTrue(idx < len(model.attachments) or idx == 0xFFFF)
            for i in range(n_lut):
                idx = L.u16(model.raw, o_lut + 2 * i)
                if i in ids:
                    self.assertNotEqual(idx, 0xFFFF)
                    self.assertEqual(model.attachments[idx].id, i)
                else:
                    self.assertEqual(idx, 0xFFFF)


# ---------------------------------------------------------------- synthetic M2 builders
# Minimal v264 headers: only the tables the graft/flyseq code reads are populated.
QUAT = [bytes([i]) * 8 for i in range(8)]


def _append(buf, data):
    while len(buf) % 4:
        buf.append(0)
    ofs = len(buf)
    buf += data
    return ofs


def _append_table(buf, field, data, item_size):
    ofs = _append(buf, data)
    struct.pack_into("<II", buf, field, len(data) // item_size, ofs)
    return ofs


def _seq_records(seqs):
    """seqs: (id, variation, length_ms, external) -> ANIMATIONS table bytes."""
    out = bytearray()
    for i, (sid, var, length, external) in enumerate(seqs):
        rec = bytearray(L.STRIDE_ANIM)
        struct.pack_into("<HH", rec, 0, sid, var)
        struct.pack_into("<I", rec, 4, length)
        struct.pack_into("<f", rec, 8, 1.0)
        struct.pack_into("<I", rec, 0xC, 0 if external else 0x130)
        struct.pack_into("<H", rec, 0x3E, 0x1000 + i)  # distinct tail, must survive repurpose
        out += rec
    return bytes(out)


def _host_m2(seqs, bones=1, n_lut=8):
    buf = bytearray(L.Header.HEADER_SIZE)
    _append_table(buf, L.Header.ANIMATIONS, _seq_records(seqs), L.STRIDE_ANIM)
    _append_table(buf, L.Header.BONES, bytes(L.STRIDE_BONE * bones), L.STRIDE_BONE)
    _append_table(buf, L.Header.ANIM_LOOKUP, struct.pack(f"<{n_lut}H", *([L.NONE] * n_lut)), 2)
    return buf


def _set_rotation_track(buf, bone, nseq, blocks, interp=1):
    """blocks: {seq_idx: (times, values)}; missing sequences get empty (0, 0) pairs."""
    ts_pairs, val_pairs = [], []
    for i in range(nseq):
        times, values = blocks.get(i, ([], []))
        if not times:
            ts_pairs.append((0, 0))
            val_pairs.append((0, 0))
            continue
        ofs = _append(buf, struct.pack(f"<{len(times)}I", *times) + b"".join(values))
        ts_pairs.append((len(times), ofs))
        val_pairs.append((len(times), ofs + 4 * len(times)))
    ts_ofs = _append(buf, b"".join(struct.pack("<II", c, o) for c, o in ts_pairs))
    val_ofs = _append(buf, b"".join(struct.pack("<II", c, o) for c, o in val_pairs))
    _, ob = L.arr(buf, L.Header.BONES)
    struct.pack_into(
        "<HHIIII",
        buf,
        ob + L.STRIDE_BONE * bone + L.BONE_TRACK_ROTATION,
        interp,
        L.NONE,
        nseq,
        ts_ofs,
        nseq,
        val_ofs,
    )


def _donor_m2(seqs, blocks, bone=0):
    buf = _host_m2(seqs, bones=bone + 1, n_lut=4)
    _set_rotation_track(buf, bone, len(seqs), blocks)
    return bytes(buf)


def _read_track(raw, rec):
    """20B track header -> (interp, gseq, tn, vn, {seq_idx: (times, values)})."""
    interp, gseq, tn, to, vn, vo = struct.unpack("<HHIIII", rec)
    blocks = {}
    for i in range(tn):
        cnt, tofs = struct.unpack_from("<II", raw, to + 8 * i)
        _, vofs = struct.unpack_from("<II", raw, vo + 8 * i)
        blocks[i] = (
            list(struct.unpack_from(f"<{cnt}I", raw, tofs)) if cnt else [],
            [raw[vofs + 8 * k : vofs + 8 * (k + 1)] for k in range(cnt)],
        )
    return interp, gseq, tn, vn, blocks


def _bone_rotation(raw, bone):
    _, ob = L.arr(raw, L.Header.BONES)
    base = ob + L.STRIDE_BONE * bone + L.BONE_TRACK_ROTATION
    return raw[base : base + L.STRIDE_TRACK]


def _client_lookup(raw, anim_id):
    """Client ANIM_LOOKUP probe: id % nLut with quadratic probing over var==0 records."""
    n, o = L.arr(raw, L.Header.ANIMATIONS)
    nl, ol = L.arr(raw, L.Header.ANIM_LOOKUP)
    slot = anim_id % nl
    k = 1
    while k <= nl:
        idx = L.u16(raw, ol + 2 * slot)
        if idx == L.NONE:
            return None
        if idx < n and L.u16(raw, o + L.STRIDE_ANIM * idx) == anim_id:
            return idx
        slot = (slot + k * k) % nl
        k += 1
    return None


def _rp(idx, id, src, len=None, speed=None):
    return Repurpose(idx=idx, id=id, src=src, len=len, speed=speed)


class RetimeTest(unittest.TestCase):
    KEYS: ClassVar[list[int]] = [0, 250, 500, 750, 1000]
    VALUES: ClassVar[list[bytes]] = [*QUAT[:4], QUAT[0]]

    def test_single_cycle_keeps_keys_and_closes_loop(self):
        times, values = retime(self.KEYS, self.VALUES, 1000, 1000)
        self.assertEqual(times, [0, 250, 500, 750, 1000])
        self.assertEqual(values, self.VALUES)

    def test_two_cycles_stay_strictly_monotonic_and_end_at_host_len(self):
        times, values = retime(self.KEYS, self.VALUES, 1000, 2000)
        self.assertEqual(times[-1], 2000)
        self.assertEqual(len(times), len(values))
        self.assertEqual(times, sorted(set(times)))
        self.assertEqual(values[-1], QUAT[0])

    def test_no_keys_degrades_to_single_origin_key(self):
        self.assertEqual(retime([], [], 1000, 1000), ([0], []))

    def test_zero_host_length_degrades(self):
        self.assertEqual(retime([0, 250], QUAT[:2], 1000, 0), ([0], [QUAT[0]]))

    def test_half_cycle_closes_first_half(self):
        self.assertEqual(
            half_cycle(self.KEYS, self.VALUES, 1000),
            ([0, 250, 500], [QUAT[0], QUAT[1], QUAT[0]], 500),
        )

    def test_half_cycle_noop_on_degenerate_loop(self):
        self.assertEqual(half_cycle([0], [QUAT[0]], 0), ([0], [QUAT[0]], 0))


class GraftAnimTest(unittest.TestCase):
    HOST_SEQS: ClassVar[list[tuple[int, int, int, bool]]] = [
        (193, 0, 1000, False),
        (229, 0, 1000, False),
        (5, 0, 0, True),
    ]
    DONOR_SEQS: ClassVar[list[tuple[int, int, int, bool]]] = [(143, 0, 1000, False)]
    DONOR_TIMES: ClassVar[list[int]] = [0, 250, 500, 750, 1000]
    DONOR_VALUES: ClassVar[list[bytes]] = [*QUAT[:4], QUAT[0]]

    def _donor(self):
        return _donor_m2(self.DONOR_SEQS, {0: (self.DONOR_TIMES, self.DONOR_VALUES)})

    def _host(self):
        return _host_m2(self.HOST_SEQS, bones=2, n_lut=8)

    def test_donor_index_int_takes_first_record_with_that_id(self):
        seqs = [(143, 1, 1000, False), (143, 0, 1000, False)]
        self.assertEqual(donor_index(seqs, 143), 0)

    def test_donor_index_honours_id_var_string(self):
        seqs = [(143, 0, 1000, False), (143, 1, 1000, False)]
        self.assertEqual(donor_index(seqs, "143:1"), 1)

    def test_donor_index_missing_raises(self):
        with self.assertRaises(GraftAnimError):
            donor_index([(143, 0, 1000, False)], 999)

    def test_read_block_returns_keys(self):
        self.assertEqual(
            read_block(self._donor(), 0, 0),
            (5, self.DONOR_TIMES, self.DONOR_VALUES),
        )

    def test_read_block_empty_sequence(self):
        donor = _donor_m2(self.DONOR_SEQS, {})
        self.assertEqual(read_block(donor, 0, 0), (0, [], []))

    def test_read_block_rejects_foreign_track(self):
        donor = bytearray(self._donor())
        _set_rotation_track(donor, 0, 1, {0: (self.DONOR_TIMES, self.DONOR_VALUES)}, interp=0)
        with self.assertRaises(GraftAnimError):
            read_block(bytes(donor), 0, 0)

    def test_build_rotation_track_half_and_full(self):
        ap = Appender(self._host())
        host_seqs = sequence_table(bytes(ap.buf))
        rec = build_rotation_track(ap, self._donor(), 0, [0, 0, None], host_seqs, {193})
        interp, gseq, tn, vn, blocks = _read_track(bytes(ap.buf), rec)
        self.assertEqual((interp, gseq, tn, vn), (1, L.NONE, 3, 3))
        # half cycle: donor_len 500 played twice over the 1000ms host loop
        self.assertEqual(blocks[0][0], [0, 250, 500, 501, 750, 1000])
        self.assertEqual(blocks[0][1], [QUAT[0], QUAT[1], QUAT[0], QUAT[0], QUAT[1], QUAT[0]])
        self.assertEqual(blocks[1], (self.DONOR_TIMES, self.DONOR_VALUES))
        self.assertEqual(blocks[2], ([], []))

    def test_apply_bone_animation_report_and_external_pairs(self):
        ap = Appender(self._host())
        report = apply_bone_animation(ap, self._donor(), {0: 1}, {}, 143, half_cycles={193})
        self.assertEqual(
            report,
            {
                "host_sequences": 3,
                "external": 1,
                "donor_sequences_used": [(0, 143, 1000)],
                "bones": 1,
                "half_cycles": [193],
            },
        )
        raw = bytes(ap.buf)
        interp, gseq, tn, vn, blocks = _read_track(raw, _bone_rotation(raw, 1))
        self.assertEqual((interp, gseq, tn, vn), (1, L.NONE, 3, 3))
        self.assertEqual(blocks[0][0], [0, 250, 500, 501, 750, 1000])
        self.assertEqual(blocks[2], ([], []))  # external host sequence stays empty


class GraftChainTest(unittest.TestCase):
    """End-to-end graft.run: skin aux entries stay relative to the submesh bone window."""

    @staticmethod
    def _vertex(pos, weights, bones):
        rec = bytearray(L.STRIDE_VERTEX)
        struct.pack_into("<3f", rec, 0, *pos)
        rec[12:16] = bytes(weights)
        rec[16:20] = bytes(bones)
        return bytes(rec)

    @staticmethod
    def _donor_skin():
        batch = [0] * 12
        batch[4] = L.NONE
        batch[7] = 1
        batch[10] = L.NONE
        submesh = struct.pack("<10H7f", 0, 0, 0, 3, 0, 3, 2, 0, 2, 0, 0, 0, 0, 0, 0, 0, 1.0)
        return SkinTables(
            lookup=[0, 1, 2],
            indices=[0, 1, 2],
            aux=[0, 0, 0],
            submeshes=[submesh],
            batches=[struct.pack("<12H", *batch)],
            trail=[b"\x00" * 12],
            head_0x2c=b"\x00" * 4,
            head_0x38=b"\x00" * 8,
        )

    def test_aux_is_bone_window_relative(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            host, donor = root / "host.m2", root / "donor.m2"
            host_buf = _host_m2([], bones=1, n_lut=8)
            struct.pack_into("<I", host_buf, L.Header.NUM_VIEWS, 1)
            host.write_bytes(bytes(host_buf))
            empty_skin = SkinTables(
                lookup=[],
                indices=[],
                aux=[],
                submeshes=[],
                batches=[],
                trail=[],
                head_0x2c=b"\x00" * 4,
                head_0x38=b"\x00" * 8,
            )
            (root / "host00.skin").write_bytes(empty_skin.serialize())

            donor_buf = _host_m2([], bones=2, n_lut=4)
            _, dob = L.arr(donor_buf, L.Header.BONES)
            struct.pack_into("<h", donor_buf, dob + 8, -1)
            struct.pack_into("<h", donor_buf, dob + L.STRIDE_BONE + 8, 0)
            verts = b"".join(
                [
                    self._vertex((1.0, 0.0, 0.0), (128, 127, 0, 0), (0, 1, 0, 0)),
                    self._vertex((2.0, 0.0, 0.0), (255, 0, 0, 0), (1, 0, 0, 0)),
                    self._vertex((0.0, 1.0, 0.0), (255, 0, 0, 0), (0, 0, 0, 0)),
                ]
            )
            _append_table(donor_buf, L.Header.VERTICES, verts, L.STRIDE_VERTEX)
            name = b"wing.blp\x00"
            name_ofs = _append(donor_buf, name)
            tex_rec = struct.pack("<iiII", 0, 0, len(name), name_ofs)
            _append_table(donor_buf, L.Header.TEXTURES, tex_rec, L.STRIDE_TEXTURE)
            _append_table(donor_buf, L.Header.TEXTURE_LOOKUP, struct.pack("<H", 0), 2)
            _append_table(
                donor_buf, L.Header.MATERIALS, bytes(L.STRIDE_MATERIAL), L.STRIDE_MATERIAL
            )
            donor.write_bytes(bytes(donor_buf))
            (root / "donor00.skin").write_bytes(self._donor_skin().serialize())

            spec = GraftSpec(
                host_m2=host,
                donor_m2=donor,
                out_dir=root / "out",
                host_parent_bone=0,
                donor_bones=[0, 1],
                donor_submeshes=[0],
                scale=1.0,
                target_point=[0.0, 0.0, 0.0],
                root_point=[0.0, 0.0, 0.0],
                combo_start=5,
            )
            report = run_graft(spec)
            out_raw = (root / "out" / "host.m2").read_bytes()
            out_skin = SkinTables.parse((root / "out" / "host00.skin").read_bytes())

        self.assertEqual(report["groups"][0]["combo"], [1, 2])
        self.assertEqual(report["groups"][0]["combo_base"], 5)
        sub = submesh_fields(out_skin.submeshes[-1])
        bone_count, combo_idx = sub[6], sub[7]
        self.assertEqual((bone_count, combo_idx), (2, 5))
        self.assertEqual(out_skin.aux, [0x100, 1, 0])
        nl, ol = L.arr(out_raw, L.Header.BONE_LOOKUP)
        table = [L.u16(out_raw, ol + 2 * i) for i in range(nl)]
        _, vofs = L.arr(out_raw, L.Header.VERTICES)
        for i, aux in enumerate(out_skin.aux):
            base = vofs + L.STRIDE_VERTEX * i
            weights = out_raw[base + 12 : base + 16]
            bones = out_raw[base + 16 : base + 20]
            for slot in range(4):
                if not weights[slot]:
                    continue
                rel = (aux >> (8 * slot)) & 0xFF
                self.assertLess(rel, bone_count)
                self.assertEqual(table[combo_idx + rel], bones[slot])


class FlyseqTest(unittest.TestCase):
    HOST_SEQS: ClassVar[list[tuple[int, int, int, bool]]] = [
        (143, 0, 1000, False),
        (88, 0, 1000, False),
    ]

    def _host(self, bones=2):
        buf = _host_m2(self.HOST_SEQS, bones=bones, n_lut=8)
        # bone 0 carries a per-sequence rotation pair table so cloning can be observed
        _set_rotation_track(buf, 0, 2, {0: ([0, 500, 1000], [QUAT[0], QUAT[1], QUAT[0]])})
        return buf

    def _donor(self):
        return _donor_m2(
            [(143, 0, 1000, False)], {0: ([0, 250, 500, 750, 1000], [*QUAT[:4], QUAT[0]])}
        )

    def _spec(self, host, donor, backup, out):
        return FlySpec(
            host_m2=host,
            donor_m2=donor,
            bone_map={0: 1},
            default_anim=143,
            anim_map={},
            half_cycles=[],
            repurpose=[_rp(idx=1, id=229, src=0, speed=0.0)],
            backup=backup,
            out_m2=out,
        )

    def test_rebuild_lookup_matches_client_probe(self):
        buf = self._host()
        report = rebuild_lookup(buf)
        self.assertEqual(report["inserted"], 2)
        raw = bytes(buf)
        for i, (sid, var, _, _) in enumerate(self.HOST_SEQS):
            self.assertEqual(_client_lookup(raw, sid), i, f"id {sid} var {var}")

    def test_rebuild_lookup_skips_variations(self):
        buf = _host_m2([(143, 0, 1000, False), (143, 1, 1000, False)], bones=1, n_lut=8)
        self.assertEqual(rebuild_lookup(buf)["inserted"], 1)
        nl, ol = L.arr(buf, L.Header.ANIM_LOOKUP)
        self.assertNotIn(1, struct.unpack_from(f"<{nl}H", buf, ol))

    def test_rebuild_lookup_full_table_raises(self):
        buf = _host_m2(self.HOST_SEQS, bones=1, n_lut=1)
        with self.assertRaises(FlyseqError):
            rebuild_lookup(buf)

    def test_copy_pair_entries_clones_source_slot(self):
        buf = self._host()
        report = copy_pair_entries(buf, [_rp(idx=1, id=229, src=0)])
        self.assertEqual(report["bone_ts_tables"], 1)
        self.assertEqual(report["bone_val_tables"], 1)
        raw = bytes(buf)
        _, _, _, to, _, vo = struct.unpack("<HHIIII", _bone_rotation(raw, 0))
        self.assertEqual(struct.unpack_from("<II", raw, to + 8), struct.unpack_from("<II", raw, to))
        self.assertEqual(struct.unpack_from("<II", raw, vo + 8), struct.unpack_from("<II", raw, vo))

    def test_copy_pair_entries_rejects_unexpected_event_table(self):
        buf = self._host()
        rec = bytearray(36)
        struct.pack_into("<II", rec, 28, 1, 0)  # times count != nseq
        _append_table(buf, L.Header.EVENTS, bytes(rec), 36)
        with self.assertRaises(FlyseqError):
            copy_pair_entries(buf, [_rp(idx=1, id=229, src=0)])

    def test_repurpose_records_rewrites_header_fields(self):
        buf = self._host()
        repurpose_records(buf, [_rp(idx=1, id=229, src=0, len=667, speed=0.0)])
        raw = bytes(buf)
        _, o = L.arr(raw, L.Header.ANIMATIONS)
        rec = raw[o + L.STRIDE_ANIM : o + 2 * L.STRIDE_ANIM]
        self.assertEqual(struct.unpack_from("<HH", rec, 0), (229, 0))
        self.assertEqual(struct.unpack_from("<I", rec, 4)[0], 667)
        self.assertEqual(struct.unpack_from("<f", rec, 8)[0], 0.0)
        self.assertEqual(struct.unpack_from("<I", rec, 0xC)[0], 0x130)  # body cloned from src
        self.assertEqual(struct.unpack_from("<I", rec, 0x10)[0], 32767)
        self.assertEqual(struct.unpack_from("<h", rec, 0x3C)[0], -1)
        self.assertEqual(struct.unpack_from("<H", rec, 0x3E)[0], 0x1001)  # own tail kept
        self.assertEqual(struct.unpack_from("<HH", raw, o), (143, 0))  # source untouched

    def test_flyspec_load_full(self):
        spec = {
            "host_m2": "h.m2",
            "donor_m2": "d.m2",
            "backup": "h.m2.bak",
            "out_m2": "o.m2",
            "bone_map": {"10": 105},
            "default_anim": 143,
            "anim_map": {"193": 193},
            "half_cycles": [193],
            "repurpose": [{"idx": 23, "id": 229, "src": 0, "len": 667, "speed": 0.0}],
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "spec.json"
            p.write_text(json.dumps(spec), encoding="utf-8")
            loaded = FlySpec.load(p)
        self.assertEqual(loaded.host_m2, Path("h.m2"))
        self.assertEqual(loaded.donor_m2, Path("d.m2"))
        self.assertEqual(loaded.backup, Path("h.m2.bak"))
        self.assertEqual(loaded.out_m2, Path("o.m2"))
        self.assertEqual(loaded.bone_map, {10: 105})
        self.assertEqual(loaded.anim_map, {193: 193})
        self.assertEqual(loaded.half_cycles, [193])
        self.assertEqual(loaded.repurpose, [_rp(idx=23, id=229, src=0, len=667, speed=0.0)])

    def test_flyspec_load_minimal_defaults(self):
        spec = {
            "host_m2": "h.m2",
            "donor_m2": "d.m2",
            "bone_map": {},
            "default_anim": 143,
            "repurpose": [{"idx": 1, "id": 229, "src": 0}],
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "spec.json"
            p.write_text(json.dumps(spec), encoding="utf-8")
            loaded = FlySpec.load(p)
        self.assertEqual((loaded.anim_map, loaded.half_cycles), ({}, []))
        self.assertIsNone(loaded.backup)
        self.assertIsNone(loaded.out_m2)
        self.assertIsNone(loaded.repurpose[0]["len"])
        self.assertIsNone(loaded.repurpose[0]["speed"])

    def test_run_repurposes_and_regrafts(self):
        original = bytes(self._host())
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            host, donor = root / "host.m2", root / "donor.m2"
            host.write_bytes(original)
            donor.write_bytes(self._donor())
            backup, out = root / "host.m2.bak", root / "out.m2"
            report = run_flyseq(self._spec(host, donor, backup, out))
            raw = out.read_bytes()
            self.assertEqual(backup.read_bytes(), original)
            self.assertEqual(host.read_bytes(), original)  # out_m2 given -> host untouched
        self.assertEqual(report["lookup"]["inserted"], 2)
        self.assertEqual(report["repurposed"][0]["from"], (88, 0))
        self.assertEqual(report["repurposed"][0]["to"], (229, 0))
        self.assertEqual(report["repurposed"][0]["body_from"], 0)
        self.assertEqual(_client_lookup(raw, 229), 1)
        interp, gseq, tn, vn, blocks = _read_track(raw, _bone_rotation(raw, 1))
        self.assertEqual((interp, gseq, tn, vn), (1, L.NONE, 2, 2))
        self.assertEqual(blocks[1], ([0, 250, 500, 750, 1000], [*QUAT[:4], QUAT[0]]))
        # cloned pair entry on the untouched bone 0 now points at the source block
        _, _, _, to, _, _ = struct.unpack("<HHIIII", _bone_rotation(raw, 0))
        self.assertEqual(struct.unpack_from("<II", raw, to + 8), struct.unpack_from("<II", raw, to))

    def test_run_refuses_existing_backup(self):
        original = bytes(self._host())
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            host, donor = root / "host.m2", root / "donor.m2"
            host.write_bytes(original)
            donor.write_bytes(self._donor())
            backup, out = root / "host.m2.bak", root / "out.m2"
            backup.write_bytes(b"previous run")
            with self.assertRaises(FlyseqError):
                run_flyseq(self._spec(host, donor, backup, out))
            self.assertEqual(host.read_bytes(), original)
            self.assertEqual(backup.read_bytes(), b"previous run")
            self.assertFalse(out.exists())


@unittest.skipUnless(REAL_FLYSEQ_SPEC.exists(), "real flyseq corpus not present")
class RealFlyseqTest(unittest.TestCase):
    def test_real_spec_repurposes_and_keeps_lookup_resolvable(self):
        spec = FlySpec.load(REAL_FLYSEQ_SPEC)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out.m2"
            spec = dataclasses.replace(
                spec,
                host_m2=REPO_ROOT / spec.host_m2,
                donor_m2=REPO_ROOT / spec.donor_m2,
                backup=None,
                out_m2=out,
            )
            report = run_flyseq(spec)
            raw = out.read_bytes()
        self.assertEqual(len(spec.repurpose), 15)
        self.assertEqual(report["animation"]["half_cycles"], [])
        nseq, o = L.arr(raw, L.Header.ANIMATIONS)
        self.assertEqual(
            {e["id"] for e in spec.repurpose} & {4, 5, 13}, set()
        )  # ground Run/Walk/WB keep original leg run
        for gid in (4, 5, 13):
            idx = _client_lookup(raw, gid)
            self.assertIsNotNone(idx, f"ground id {gid} unresolvable")
            self.assertNotEqual(struct.unpack_from("<f", raw, o + L.STRIDE_ANIM * idx + 8)[0], 0.0)
        for entry in spec.repurpose:
            idx = _client_lookup(raw, entry["id"])
            self.assertIsNotNone(idx, f"fly id {entry['id']} unresolvable")
            self.assertEqual(
                struct.unpack_from("<HH", raw, o + L.STRIDE_ANIM * idx), (entry["id"], 0)
            )
            if entry["id"] in (
                41,
                42,
                43,
                44,
                45,
                193,
            ):  # air family: original tiger body at 1x, no speed scaling
                self.assertEqual(struct.unpack_from("<f", raw, o + L.STRIDE_ANIM * idx + 8)[0], 0.0)
        for host_bone in spec.bone_map.values():
            interp, gseq, tn, vn, _ = _read_track(raw, _bone_rotation(raw, host_bone))
            self.assertEqual((interp, gseq, tn, vn), (1, L.NONE, nseq, nseq))


def _repair_m2_bytes(
    records,
    *,
    anim_offset=0x140,
    lookup=(),
    global_flags=0x8,
    group_header=None,
    group_array=(1, 4),
    group_array_offset=0x300,
    total_size=0x340,
    magic=b"MD20",
):
    """Synthetic MD20 v264 with the header fields repair_anim_stand reads."""
    lookup_count = len(lookup)
    lookup_offset = 0x1C0 if lookup_count else 0
    data = bytearray(total_size)
    data[:4] = magic
    struct.pack_into("<I", data, L.Header.GLOBAL_FLAGS, global_flags)
    struct.pack_into("<II", data, L.Header.ANIMATIONS, len(records), anim_offset)
    struct.pack_into("<II", data, L.Header.ANIM_LOOKUP, lookup_count, lookup_offset)
    struct.pack_into("<I", data, L.Header.TEX_UNIT_LOOKUP + 4, group_array_offset + 4)
    for i, anim_id in enumerate(records):
        struct.pack_into("<I", data, anim_offset + i * L.STRIDE_ANIM, anim_id)
    for i, value in enumerate(lookup):
        struct.pack_into("<H", data, lookup_offset + i * 2, value)
    struct.pack_into("<HH", data, group_array_offset, *group_array)
    if group_header is not None:
        struct.pack_into("<II", data, L.Header.HEADER_SIZE, *group_header)
    return bytes(data)


class RepairAnimStandTest(unittest.TestCase):
    KEY = "mounts/test/testmount/testmount.m2"
    EXPECTED_GROUP = (2, 0x300)

    @staticmethod
    def _normal():
        return _repair_m2_bytes([0], lookup=[0] + [L.NONE] * 7)

    @staticmethod
    def _write(root, rel, data):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    @staticmethod
    def _run(root, **kwargs):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = RS.repair(root, **kwargs)
        return code, buf.getvalue()

    def test_scan_filters_and_targets(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write(root, "mounts/test/normal/normal.m2", self._normal())
            damaged = _repair_m2_bytes([0, 0], anim_offset=0x130, lookup=[1] + [L.NONE] * 7)
            self._write(root, "mounts/test/damaged/damaged.m2", damaged)
            self._write(root, "mounts/test/short/short.m2", b"MD20" + b"\0" * 16)
            self._write(root, "mounts/test/notm2/notm2.m2", _repair_m2_bytes([0], magic=b"XXXX"))
            (root / "notes.txt").write_text("x")
            keys = [m.key for m in RS.scan(root)]
        self.assertEqual(keys, ["mounts/test/damaged/damaged.m2"])

    def test_restores_damaged_group_header(self):
        data = _repair_m2_bytes([0, 0], anim_offset=0x130, lookup=[1] + [L.NONE] * 7)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = self._write(root, self.KEY, data)
            backup_base = root / "backup"

            code, out = self._run(root)
            self.assertEqual(code, 0)
            self.assertIn("组头 (0, 0x0) → (2, 0x300)", out)
            self.assertIn("待处理项 0", out)
            self.assertEqual(path.read_bytes(), data)

            code, out = self._run(root, apply=True, backup_base=backup_base)
            self.assertEqual(code, 0)
            self.assertIn("已恢复组头 1 个", out)
            fixed = path.read_bytes()
            self.assertEqual((L.u32(fixed, 0x130), L.u32(fixed, 0x134)), self.EXPECTED_GROUP)
            backups = list(backup_base.rglob("*.m2"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_bytes(), data)

    def test_damaged_group_bad_array_blocks_write(self):
        data = _repair_m2_bytes(
            [0, 0],
            anim_offset=0x130,
            lookup=[1] + [L.NONE] * 7,
            group_array=(9, 9),
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = self._write(root, self.KEY, data)
            backup_base = root / "backup"
            code, out = self._run(root, apply=True, backup_base=backup_base)
            self.assertEqual(path.read_bytes(), data)
            self.assertFalse(backup_base.exists())
        self.assertEqual(code, 1)
        self.assertIn("[组数组内容异常]", out)

    def test_promotes_variant_record_as_stand(self):
        lookup = [L.NONE] * 8
        lookup[4] = 0
        data = _repair_m2_bytes([4, 0x10000], lookup=lookup)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = self._write(root, self.KEY, data)
            backup_base = root / "backup"
            with mock.patch.dict(RS.STAND_PROMOTION, {self.KEY: (1, 0x10000)}):
                code, out = self._run(root)
                self.assertEqual(code, 0)
                self.assertIn("提升记录 #1（animID 65536 → 0）", out)
                self.assertEqual(path.read_bytes(), data)

                code, out = self._run(root, apply=True, backup_base=backup_base)
            self.assertEqual(code, 0)
            self.assertIn("提升站立动画 1 个", out)
            fixed = RS.M2File(path, root)
            self.assertEqual(fixed.anim_id(0), 4)
            self.assertEqual(fixed.anim_id(1), 0)
            self.assertEqual(fixed.lookup()[0], 1)
            self.assertTrue(fixed.has_stand())

    def test_promotion_mismatch_reports_and_skips_write(self):
        lookup = [L.NONE] * 8
        lookup[4] = 0
        data = _repair_m2_bytes([4, 0x10000], lookup=lookup)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = self._write(root, self.KEY, data)
            backup_base = root / "backup"
            with mock.patch.dict(RS.STAND_PROMOTION, {self.KEY: (1, 0x10001)}):
                code, out = self._run(root, apply=True, backup_base=backup_base)
            self.assertEqual(path.read_bytes(), data)
            self.assertFalse(backup_base.exists())
        self.assertEqual(code, 1)
        self.assertIn("[提升失败]", out)

    def test_rebuilds_anim_table_with_stand(self):
        # 损坏态：表在 0x130，record 0 的 animID 被写成 0（组头 (0,0)），
        # 恢复组头后 record 0 变回 animID=2，查找表 slot0 → 0 查不到站立动画。
        data = _repair_m2_bytes([0, 4], anim_offset=0x130, lookup=[0] + [L.NONE] * 7)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = self._write(root, self.KEY, data)
            backup_base = root / "backup"
            with mock.patch.dict(RS.STAND_TABLE_REBUILD, {self.KEY: {"stand_from": 1}}):
                code, out = self._run(root, apply=True, backup_base=backup_base)
            self.assertEqual(code, 0)
            self.assertIn("重建动画表到文件尾", out)
            self.assertIn("重建动画表 1 个", out)
            fixed = RS.M2File(path, root)
            self.assertNotEqual(fixed.anim_offset, 0x130)
            self.assertEqual(fixed.anim_offset % 16, 0)
            self.assertEqual(fixed.anim_id(0), 0)
            self.assertEqual(fixed.anim_id(1), 4)
            self.assertEqual(fixed.group_header(), self.EXPECTED_GROUP)
            self.assertTrue(fixed.has_stand())
            self.assertEqual(len(list(backup_base.rglob("*.m2"))), 1)

    def test_known_skip_restores_header_only(self):
        data = _repair_m2_bytes([0, 4], anim_offset=0x130, lookup=[0] + [L.NONE] * 7)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = self._write(root, self.KEY, data)
            backup_base = root / "backup"
            with mock.patch.dict(RS.STAND_SKIP, {self.KEY: "未登记模型，客户端从不加载"}):
                code, out = self._run(root, apply=True, backup_base=backup_base)
            self.assertEqual(code, 0)
            self.assertIn("[已知跳过] 未登记模型，客户端从不加载，只恢复组头", out)
            fixed = path.read_bytes()
            self.assertEqual((L.u32(fixed, 0x130), L.u32(fixed, 0x134)), self.EXPECTED_GROUP)
            self.assertEqual(len(list(backup_base.rglob("*.m2"))), 1)

    def test_unknown_missing_stand_reports_problem(self):
        data = _repair_m2_bytes([4], lookup=[L.NONE] * 8)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write(root, self.KEY, data)
            code, out = self._run(root)
        self.assertEqual(code, 1)
        self.assertIn("找不到站立动画（animID=0）", out)
        self.assertIn("[缺站立动画方案] 没有可复用的变体记录，保持原样", out)

    def test_cli_dry_run_normal_dir(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write(root, self.KEY, self._normal())
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = cli_main(["repair-anim-stand", str(root)])
        self.assertEqual(code, 0)
        self.assertIn("组头与站立动画均正常，无需修复。", buf.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
