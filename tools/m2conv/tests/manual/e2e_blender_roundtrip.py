"""m2conv 的无头 Blender 往返端到端脚本（手工运行 —— 未接入 CI）。

依赖环境：需要 Blender.app 二进制以及 LunNova/blender-m2i-scripts 分叉仓库的检出。运行完整链路：

    # 1) M2 -> m2i
    PYTHONPATH=tools python3 -m m2conv.cli to-m2i <model.m2> /tmp/in.m2i

    # 2) 无头 Blender 往返（可选移动挂点）
    blender --background --factory-startup \
        --python tools/m2conv/tests/manual/e2e_blender_roundtrip.py -- \
        /tmp/in.m2i /tmp/out.m2i [ATTACH_ID dx dy dz ...]

    # 3) 回并并校验
    PYTHONPATH=tools python3 -m m2conv.cli apply <model.m2> /tmp/out.m2i
    PYTHONPATH=tools python3 -m m2conv.cli diff <model.orig.m2> <model.m2>

挂点增量是 WoW 空间：dx=前(+x)，dy=左(+y)，dz=上(+z)；
脚本会将其换算为 Blender 空物体的位置轴。

环境变量 M2I_SCRIPTS_DIR 指向分叉仓库检出目录（默认 /tmp/m2i-scripts）。"""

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
