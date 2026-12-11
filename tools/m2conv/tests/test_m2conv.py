"""m2conv tests: unit (synthetic m2i roundtrip) + integration (real mount file).

Run:
    python3 tools/m2conv/tests/test_m2conv.py          (direct)
    python3 -m pytest tools/m2conv/tests -q            (pytest)
"""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from m2conv import layout as L  # noqa: E402
from m2conv.apply import ApplyError, _match_vertices, apply_m2i  # noqa: E402
from m2conv.m2i import (  # noqa: E402
    M2IAttachment, M2IBone, M2IMesh, M2IFile, M2IVertex, read_m2i, write_m2i,
)
from m2conv.model import read_m2  # noqa: E402
from m2conv.to_m2i import m2_to_m2i  # noqa: E402

REAL_M2 = REPO_ROOT / "sources/mounts/Saber2秘魔刃豹/Saber2/Saber2Mount.m2"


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
        pos=(1.5, -2.25, 3.0), weights=(255, 0, 0, 0), bones=(7, 0, 0, 0),
        normal=(0.0, 0.0, 1.0), tex=(0.25, 0.75), tex2=(0.0, 0.0),
    )
    mesh = M2IMesh(
        id=0, description="sub0", material_override=-1, shader_id=32768,
        blend_mode=1, render_flags=0x15,
        texture_types=[0, 11, -1, -1],
        texture_names=["creature\\wolf\\wolf.blp", "", "", ""],
        original_mesh_index=0, level=0,
        vertices=[v], triangles=[(0, 0, 0)],
    )
    f.meshes.append(mesh)
    f.bones.append(M2IBone(
        index=0, parent=-1, position=(0.5, 0.25, 1.0), has_data=True,
        flags=0x200, submesh_id=0, unknown0=0xABCD, unknown1=0x1234,
    ))
    f.attachments.append(M2IAttachment(
        id=0, parent=0, position=(-0.5, 0.0, 1.25), scale=1.0,
    ))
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
        return M2IVertex(pos=pos, weights=weights, bones=bones,
                         normal=(0, 0, 1), tex=tex, tex2=(0.0, 0.0))

    def test_exact_positions(self):
        orig = [self._v((0, 0, 0)), self._v((1, 0, 0))]
        m2i = [self._v((1, 0, 0)), self._v((0, 0, 0))]
        self.assertEqual(_match_vertices(orig, m2i, 0), {0: 1, 1: 0})

    def test_signature_breaks_position_ties(self):
        orig = [self._v((0, 0, 0), tex=(0.1, 0.2)), self._v((0, 0, 0), tex=(0.3, 0.4))]
        m2i = [self._v((0, 0, 0), tex=(0.3, 0.4)), self._v((0, 0, 0), tex=(0.1, 0.2))]
        self.assertEqual(_match_vertices(orig, m2i, 0), {0: 1, 1: 0})

    def test_nearest_fallback(self):
        orig = [self._v((0, 0, 0)), self._v((1, 0, 0))]
        m2i = [self._v((0.99, 0, 0)), self._v((-0.01, 0, 0))]
        self.assertEqual(_match_vertices(orig, m2i, 0), {0: 1, 1: 0})

    def test_count_change_refused(self):
        orig = [self._v((0, 0, 0))]
        m2i = [self._v((0, 0, 0)), self._v((1, 0, 0))]
        with self.assertRaises(ApplyError):
            _match_vertices(orig, m2i, 0)

    def test_dedupe_rig_conflict_refused(self):
        orig = [self._v((0, 0, 0), bones=(1, 0, 0, 0)), self._v((0, 0, 0), bones=(2, 0, 0, 0))]
        m2i = [self._v((0, 0, 0), bones=(1, 0, 0, 0)),
               self._v((0, 0, 0), bones=(1, 0, 0, 0))]
        with self.assertRaises(ApplyError):
            _match_vertices(orig, m2i, 0)


@unittest.skipUnless(REAL_M2.exists(), "real mount corpus not present")
class RealFileTest(unittest.TestCase):
    def test_to_m2i_and_readback(self):
        f, warnings = m2_to_m2i(REAL_M2, "/tmp/m2conv_test.m2i")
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
            f, _ = m2_to_m2i(copy, "/tmp/m2conv_test_apply.m2i")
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
            f.attachments.append(M2IAttachment(
                id=new_id, parent=f.attachments[0].parent,
                position=(1.0, 2.0, 3.0), scale=1.0,
            ))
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
