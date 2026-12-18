"""Headless Blender roundtrip E2E for m2conv (manual — not wired into CI).

Environment-dependent: needs the Blender.app binary and a checkout of the
LunNova/blender-m2i-scripts fork. Run the full chain:

    # 1) M2 -> m2i
    PYTHONPATH=tools python3 -m m2conv.cli to-m2i <model.m2> /tmp/in.m2i

    # 2) headless Blender roundtrip (optionally move attachments)
    blender --background --factory-startup \
        --python tools/m2conv/tests/manual/e2e_blender_roundtrip.py -- \
        /tmp/in.m2i /tmp/out.m2i [ATTACH_ID dx dy dz ...]

    # 3) merge back and verify
    PYTHONPATH=tools python3 -m m2conv.cli apply <model.m2> /tmp/out.m2i
    PYTHONPATH=tools python3 -m m2conv.cli diff <model.orig.m2> <model.m2>

Attachment deltas are WoW-space: dx=forward(+x), dy=left(+y), dz=up(+z);
the script translates them to Blender empty location axes.

M2I_SCRIPTS_DIR env var points at the fork checkout (default /tmp/m2i-scripts).
"""

import os
import sys
import traceback

M2I_SCRIPTS_DIR = os.environ.get("M2I_SCRIPTS_DIR", "/tmp/m2i-scripts")

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
if len(argv) < 2:
    print("usage: -- <in.m2i> <out.m2i> [ATTACH_ID dx dy dz ...]", file=sys.stderr)
    sys.exit(2)

in_path, out_path = argv[0], argv[1]
moves = [
    (int(argv[i]), float(argv[i + 1]), float(argv[i + 2]), float(argv[i + 3]))
    for i in range(2, len(argv), 4)
]

sys.path.insert(0, M2I_SCRIPTS_DIR)

import bpy  # noqa: E402
import WowTools  # noqa: E402

try:
    WowTools.register()
    WowTools.io_import_wow_m2i.DoImport(in_path)
    for att_id, dx, dy, dz in moves:
        att = bpy.data.objects[f"Attach{att_id:02d}"]
        att.location.y += dx  # Blender +y -> WoW forward
        att.location.x -= dy  # Blender -x -> WoW left
        att.location.z += dz
        print(f"moved Attach{att_id:02d} by WoW ({dx}, {dy}, {dz})", file=sys.stderr)
    WowTools.io_export_wow_m2i.DoExport(out_path)
    print(f"E2E roundtrip done: {in_path} -> {out_path}", file=sys.stderr)
except Exception:
    traceback.print_exc()
    sys.exit(1)
