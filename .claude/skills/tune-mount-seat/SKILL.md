---
name: tune-mount-seat
description: >
  调试 3.3.5a 坐骑的骑手比例/落点（CDI.scale、CMD.mount_height、att0 与骨骼 pivot、
  零售回迁模型骨骼缩放轨巨化根修）以及多人载具乘客/商贩座位定位（VehicleSeat 经
  Wow.exe 0xA2D3F0 查表映射原生 M2 挂点或回退偏移）。结合 m2conv + 无头 Blender
  完成可复现、有备份的几何与挂点调整。
argument-hint: <mount-id> [probe|rider|passenger]
allowed-tools: [Read, Edit, Bash, Grep, Glob]
model: sonnet
---

# /tune-mount-seat

用「静态几何/挂点探针 + `m2conv`/Blender 编辑 + `Vehicle`/`VehicleSeat` 映射」系统化调好坐骑的骑手位置、体型比例与多人乘客/商贩座位，避免盲猜偏移和无效迭代。

## 核心机制速查（3.3.5a 反汇编 + 实机定案）

### 1. 骑手比例、高度与巨化排查

- **骑手不随坐骑缩放**：`CreatureDisplayInfo.CreatureModelScale`（`CDI.scale`）只缩放坐骑模型，3.3.5 客户端默认对骑手抵消该缩放，骑手恒为自身 1.0× 体型。
- **`CreatureModelData.MountHeight` 随 `CDI.scale` 乘算**：YAML 的 `mount_height` 应填**模型原生单位下的鞍座高度**（即 `att0.pos.z`），调坐骑整体大小只需改 `CDI.scale`，无需反复换算 `mount_height`。
- **零售回迁模型「骑手 5× 巨化」陷阱**：部分零售模型（如 `brontosauruspack.m2` 顶点本身为 5×、原版 `CDI.scale=0.2`）在 `att0` 所属骨骼的缩放轨里写了 `(5.0, 5.0, 5.0)` 用来抵消 `CDI.scale`。3.3.5 客户端对骑手本就会抵消缩放，叠加后骑手会被放大成巨人。**遇到骑手与坐骑/NPC 体型比例严重失调，先查 `att0` 骨骼缩放轨**，不要试图盲目放大 `CDI.scale` 迁就骑手。
- **封闭几何边界**：`MountHeight` 只对骑手坐在模型外部的坐骑有效；若坐骑是封闭吊篮/舱体导致「召唤后无人」，先拍远景 360° 排除垃圾占位挂点，再看顶点分布判断骑手是否被壳体遮挡。

### 2. 多人骑乘 / 挂件定位（`Wow.exe` 12340 `0x7490f0` / `0xA2D3F0`）

3.3.5 客户端**不是**把 `VehicleSeat.AttachmentID` 直接当作 M2 挂点 ID，而是查静态表 `0xA2D3F0`（长度 22）：

```text
table[0..21] = [20, 34, 19, 21, 22, 17, 23, 24, 25, 15, 16, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 0]
```

常用对应关系：

| `VehicleSeat.AttachmentID` | 映射 M2 挂点 | 典型语义 |
|---|---|---|
| `13` | `att39` | 猛犸象右座 / 雷龙上层木棚顶 / 摩托驾驶位 |
| `14` | `att40` | 猛犸象左座 / 雷龙右下摊位 / 摩托边斗 |
| `15` | `att41` | 雷龙左下摊位 |
| `16`–`20` | `att42`–`att46` | 扩展乘客挂点 |
| `21` | `att0` | `MountMain` 骑手主挂点 |
| `0` / `1` / `2` / `9` / `10` | `att20` / `att34` / `att19` / `att15` / `att16` | 常规骨骼挂点 |
| `-1` 或 `>= 22` | `-1`（无挂点） | 强制走分支 B（原点世界坐标偏移） |

两种客户端定位分支：

- **分支 A（首选：模型存在 `m2AttId`）**：乘客直接绑在 M2 挂点骨骼下，自动继承骨骼呼吸/行走晃动、载具朝向、以及不同种族的坐骑缩放（如牛头人 1.35×），客户端 `0x7491e5` 自动用 `1 / S_att` 保持乘客 1.0× 原生体型。`AttachmentOffset` 按挂点**模型局部空间**叠加；原生座位挂点直接填 **`(0, 0, 0)`** 即可。
- **分支 B（备选：模型无 `m2AttId` 或 `AttachmentID = -1`）**：回退到载具整体原点 + 朝向，偏移按世界坐标米数叠加；缺点是不随种族缩放与骨骼动画联动。

其他硬规则：
- **自建 `VehicleSeat.dbc` 必须带 `m_flags = 0xDE00800B`**（含 `CAN_ENTER_OR_EXIT = 0x02000000`）；管线常量 `backend/app/patches/exporter/templates.py` 的 `CUSTOM_VEHICLE_SEAT_DEFAULTS` 已自动按位写入。
- **UI 225 槽位对齐**：三人载具 `Vehicle.dbc` 应沿用官方 312 形态设 `seat_ids: [0, <左座>, <右座>]`（槽位 0 留空给 Aura 78 骑手，挂件 `seat_id` 填 `1` / `2`，与 `VehicleUIIndSeat` 的左右驱逐按钮一致）。

## 执行流程

### 1. 静态几何与挂点探针（必先执行，严禁盲猜）

先读取坐骑 YAML（`data/resources/mounts/<id:04d>-*.yaml`）确认 `model_folder`、`model_name`、`CDI.scale`、`CMD.mount_height` 与 `vehicle` 块，然后探测 `.m2` 真实顶点分布、挂点坐标与 `att0` 骨骼缩放轨：

```bash
# 1) m2conv 结构摘要
PYTHONPATH=tools python3 -m m2conv.cli probe "sources/mounts/<model_folder>/<内层>/<stem>.m2"

# 2) 输出真实顶点包围盒、挂点列表 + 0xA2D3F0 反查表、att0 骨骼缩放轨检查
PYTHONPATH=tools python3 - "sources/mounts/<model_folder>/<内层>/<stem>.m2" <<'PY'
import struct, sys
from pathlib import Path
from m2conv import layout as L
from m2conv.model import read_m2

A2D3F0 = [20, 34, 19, 21, 22, 17, 23, 24, 25, 15, 16, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 0]
M2_TO_SEAT = {m2_id: idx for idx, m2_id in enumerate(A2D3F0)}

path = Path(sys.argv[1])
m2 = read_m2(path)
data = bytes(m2.raw)

xs = [v.pos[0] for v in m2.vertices]
ys = [v.pos[1] for v in m2.vertices]
zs = [v.pos[2] for v in m2.vertices]
print(f"文件: {path}  nVertices={len(m2.vertices)}  nBones={len(m2.bones)}  nAttachments={len(m2.attachments)}")
print("真实顶点范围 (WoW X前/Y左/Z上):")
print(f"  X: [{min(xs):.2f}, {max(xs):.2f}] (长 {max(xs)-min(xs):.2f})")
print(f"  Y: [{min(ys):.2f}, {max(ys):.2f}] (宽 {max(ys)-min(ys):.2f})")
print(f"  Z: [{min(zs):.2f}, {max(zs):.2f}] (高 {max(zs)-min(zs):.2f})")

print("\n挂点清单 (含可用 VehicleSeat.AttachmentID):")
for i, att in enumerate(m2.attachments):
    seat_att = M2_TO_SEAT.get(att.id)
    pivot = m2.bones[att.bone].pivot if 0 <= att.bone < len(m2.bones) else (0, 0, 0)
    seat_str = f"seat_att={seat_att}" if seat_att is not None else "无映射"
    print(f"  [{i:2d}] att{att.id:<2d} ({seat_str:10s}) bone={att.bone:<3d} "
          f"pos=({att.pos[0]:6.2f}, {att.pos[1]:6.2f}, {att.pos[2]:6.2f}) "
          f"pivot=({pivot[0]:6.2f}, {pivot[1]:6.2f}, {pivot[2]:6.2f})")

# 检查 att0 所属骨骼的 scale track（M2Bone stride 88B，scaling track 在骨记录 +0x38）
n_bones, ofs_bones = L.arr(data, L.Header.BONES)
for att in m2.attachments:
    if att.id == 0 and 0 <= att.bone < n_bones:
        b_off = ofs_bones + att.bone * L.STRIDE_BONE
        s_interp, s_gseq, n_ts, o_ts, n_val, o_val = struct.unpack_from("<HhIIII", data, b_off + L.BONE_TRACK_SCALE)
        print(f"\natt0 所属骨骼 Bone {att.bone} (文件偏移 0x{b_off:x}) scaling track: "
              f"interp={s_interp} gseq={s_gseq} n_val_arrays={n_val} ofs=0x{o_val:x}")
        for k in range(min(n_val, 8)):
            cnt, sub_ofs = struct.unpack_from("<II", data, o_val + k * 8)
            if cnt and sub_ofs + cnt * 12 <= len(data):
                vals = [struct.unpack_from("<3f", data, sub_ofs + j * 12) for j in range(min(cnt, 4))]
                non_unit = [v for v in vals if any(abs(c - 1.0) > 1e-3 for c in v)]
                if non_unit:
                    print(f"  [!] 发现非 1.0 缩放轨 array[{k}] (ofs=0x{sub_ofs:x}, cnt={cnt}): {vals}")
PY
```

> **勿信 M2 头部包围盒/碰撞盒**：转换器常填入占位值，一切尺寸判断必须以真实顶点分布为准。

### 2. 调整骑手比例与落点（`rider`）

按探针结果选择最小改动路径：

#### 路径 A：仅调尺寸/高度（骑手 X/Y 已合适）

1. 按目标实机尺寸与静态顶点高度/长度的比值计算 `CDI.scale`（常规地面坐骑高度约 2.5–4.5 码，巨型雷龙约 9–10 码）。
2. YAML 中 `dbc.creature_model_data.mount_height` 设为 `att0.pos.z`（模型原生单位，不要手动乘 `scale`）。

#### 路径 B：移动骑手前后/左右位置（`m2conv` + 无头 Blender）

适用于骑手穿进背部/木棚/颈部，需要将 `att0` 移到净空鞍区（参考 `tools/m2conv/README.md`）：

1. **先备份原 `.m2`**：
   ```bash
   cp "sources/mounts/<model_folder>/<内层>/<stem>.m2" "/tmp/<stem>.orig.m2"
   ```
2. **导出 `.m2i`**：
   ```bash
   PYTHONPATH=tools python3 -m m2conv.cli to-m2i \
     "sources/mounts/<model_folder>/<内层>/<stem>.m2" /tmp/in.m2i
   ```
3. **无头 Blender 移动挂点**（WoW `+X` 前 / `+Y` 左 / `+Z` 上 → Blender `+Y` / `-X` / `+Z`）：
   ```bash
   M2I_SCRIPTS_DIR="$HOME/Library/Application Support/Blender/5.3/scripts/addons" \
   blender --background --factory-startup \
     --python tools/m2conv/tests/manual/e2e_blender_roundtrip.py -- \
     /tmp/in.m2i /tmp/out.m2i 0 <dx> <dy> <dz>
   ```
   > 如需同步移动 `att0` 所属骨骼 `pivot`（避免局部旋转偏心，如 0024 同步移 `att0` 与 `Bone 122.pivot`），可在自定义无头脚本里一并移动 `Armature` 中对应 `BoneNNN` 并导出 `.m2i`，再由 `m2conv apply` 写回。**切勿在同一无头进程中调用 `bpy.ops.wm.read_factory_settings()`**（会清除 `WowTools` 插件注册的 RNA 属性）。
4. **回写并核对差异**：
   ```bash
   PYTHONPATH=tools python3 -m m2conv.cli apply \
     "sources/mounts/<model_folder>/<内层>/<stem>.m2" /tmp/out.m2i
   PYTHONPATH=tools python3 -m m2conv.cli diff \
     "/tmp/<stem>.orig.m2" "sources/mounts/<model_folder>/<内层>/<stem>.m2"
   ```
   确认 `diff` 仅包含目标挂点（及对应骨骼 `pivot`），无顶点或多余骨骼噪声。
5. **同步更新 YAML**：把 `dbc.creature_model_data.mount_height` 改为移动后的 `att0.pos.z`。

#### 路径 C：根修 `att0` 骨骼非 1.0 缩放轨（骑手巨化/缩小）

`WowTools` 不支持写回动画轨且将 `Attachment.Scale` 硬编码为 `1.0`，因此骨骼缩放轨**不可走 Blender**：
1. 先核实该骨骼无蒙皮顶点且无子骨骼（防止连带变形坐骑本体）。
2. 备份原 `.m2` 到 `/tmp/<stem>.bak-scale`。
3. 针对探针输出的具体文件偏移 `sub_ofs`，将 `cnt` 个 `3×f32` 关键帧从 `(S, S, S)` 覆写为 `(1.0, 1.0, 1.0)`。
4. 把 YAML 的 `dbc.creature_display_info.scale` 调回模型原生缩放比（如 `0.2`），并复核 `mount_height`。

### 3. 配置多人乘客 / 商贩座位（`passenger`）

按优先级选择定位方案：

1. **首选分支 A（模型已有合适原生座位挂点）**：
   - 从步骤 1 探针输出中找到落在目标座位/摊位上的挂点（例如 `att41` 左摊、`att40` 右摊），读取对应的 `seat_att`（`15` / `14`）。
   - 自建 `Vehicle.dbc` 与 `VehicleSeat.dbc` 配置写入 YAML `vehicle` 块，`offset_x/y/z` 均设 `0.0`。
2. **微调分支 A**：若原生挂点略偏，可先用小额局部空间 `offset_x/y/z`（模型单位）微调，或用 `m2conv` + Blender 移动对应 `AttachNN` 并保持偏移为 `0.0`。
3. **新增挂点或分支 B**：若模型缺少座位挂点，可在 Blender 中新建 `Attach40`/`Attach41`（`m2conv apply` 会在 EOF 重建 `0xF0/0xF8` 挂点表，原有挂点动画轨按 ID 保留）；若确实不想改 `.m2`，才退回 `attachment_id: -1` + 世界坐标 `offset_x/y/z`（须实测牛头人等大体型种族无错位）。

YAML `vehicle` 块标准结构（参考 `0024-brontosaurusmount雄壮商队雷龙.yaml`）：

```yaml
vehicle:
  vehicle_id: 90002          # 空闲号段 90000+，勿与现有 YAML/DBC 冲突
  seat_ids:
  - 0                        # 槽位 0 留空（骑手走 Aura 78），槽位 1/2 对齐 UI 225 左右按钮
  - 90003                    # 左座
  - 90004                    # 右座
  spellclick_spell_id: 46598 # 官方通用登载法术（Aura 236）
  accessories:               # 可选：商贩/拍卖师挂件（seat_id 为 0 起槽位下标）
  - accessory_entry: 32638   # 杂货商（32638 联盟 / 32642 部落；修理商 32639/32641）
    seat_id: 1
    minion: 0
    summontype: 6
    summontimer: 30000
  - accessory_entry: 8661    # 拍卖师（8670 联盟 / 8673 部落 / 8661 中立）
    seat_id: 2
    minion: 0
    summontype: 6
    summontimer: 30000
  seats:
  - id: 90003
    attachment_id: 15        # 0xA2D3F0[15] -> M2 att41
    offset_x: 0.0
    offset_y: 0.0
    offset_z: 0.0
  - id: 90004
    attachment_id: 14        # 0xA2D3F0[14] -> M2 att40
    offset_x: 0.0
    offset_y: 0.0
    offset_z: 0.0
```

> 分配新 `vehicle_id` / `VehicleSeat.id` 前，先 Grep `data/resources/mounts/` 现有 `vehicle_id:` 与 `seats:` 避免撞号。

### 4. 验证与实机复测

1. 跑 `/verify-model mount <mount-id>` 确认模型、贴图与数据链无回归。
2. 跑 `/deploy-mount-test <mount-id>` 全量重建并部署到测试服与 Windows 客户端。
3. 实机验收要点：
   - 骑手体型比例正常（无 5× 巨化或过小），且换牛头人（1.35× 坐骑缩放）测试不穿模；
   - 坐骑跑动、原地呼吸与转向时，骑手与乘客/NPC 同步跟随晃动且朝向一致；
   - UI 225 左右座位图标与实际左右商贩/乘客对应，驱逐商贩后玩家可正常上座；
   - 商贩/拍卖师交互窗口可直接打开、无「距离太远」提示。

## 禁止踩坑

- **严禁把 M2 头 `0x88/0x90` 当成挂点表改写**：`0x88/0x90` 是 `texUnitLookup` / `transparencyLookup`；v264 挂点表在 `0xF0/0xF4`（每条 40 字节），查找表在 `0xF8/0xFC`。修改挂点请优先走 `m2conv` 而非手写二进制。
- **严禁凭猜测填 `attachment_id: 13` 当「不存在挂点」**：`0xA2D3F0[13] = att39`，许多模型（猛犸/雷龙/摩托）自带 `att39`，会意外把乘客挂到棚顶或驾驶位；想走分支 B 必须显式写 `attachment_id: -1`。
- 参考文档：`tools/m2conv/README.md`、`docs/workflows/02坐骑特性附录.md` §2.1。
