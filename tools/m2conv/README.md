# m2conv 与 Blender M2 模型编辑指南

`tools/m2conv` 是面向 WoW 3.3.5a（M2 v264）的自研 `M2 ↔ m2i` 转换与回写工具，配合 Blender 和 `WowTools`（`m2i` 8.1）插件完成坐骑/生物模型的挂点、骨骼与顶点编辑。

- 纯 Python 标准库实现，零后端依赖，无需进入 `backend/` 虚拟环境。
- 不依赖 Windows 专用工具（如 `M2ModRedux.exe`），可在 macOS / Linux 下实现交互式或无头脚本化往返编辑。

## 整体工作流

```text
原始模型 (.m2 + 00.skin)
   │  1) 备份原 .m2
   │  2) m2conv to-m2i
   ▼
中间文件 (.m2i, 版本 8.1)
   │  3) Blender（GUI 或 --background 无头脚本 + WowTools 插件）编辑并导出
   ▼
修改后的 .m2i
   │  4) m2conv apply（原地回写到目标 .m2）
   │  5) m2conv diff（对照备份核验改动）
   ▼
修改后的 .m2
```

## 1. 环境准备

### 安装 Blender

macOS（已实测 **Blender 5.3.1**，兼容 Blender 2.93+）：

```bash
brew install --cask blender
blender --version
```

### 安装 `WowTools`（m2i 8.1）插件

使用支持 Blender 2.93+ / 5.x 且默认导出 m2i 8.1 的 fork：[`LunNova/blender-m2i-scripts`](https://github.com/LunNova/blender-m2i-scripts)。

```bash
git clone https://github.com/LunNova/blender-m2i-scripts /tmp/m2i-scripts
```

**方式 A：供 Blender GUI / 常规启用（推荐复制到用户插件目录）**

将仓库内的 `WowTools/` 目录复制到对应平台的 Blender 插件目录（`<ver>` 如 `5.3`）：

- macOS：`~/Library/Application Support/Blender/<ver>/scripts/addons/WowTools`
- Linux：`~/.config/blender/<ver>/scripts/addons/WowTools`
- Windows：`%APPDATA%\Blender Foundation\Blender\<ver>\scripts\addons\WowTools`

随后在 Blender 菜单 `Edit → Preferences → Add-ons` 中搜索并勾选 **Import-Export: WoW Tools**。

**方式 B：供仓库内置无头脚本直接使用**

`tools/m2conv/tests/manual/e2e_blender_roundtrip.py` 通过环境变量 `M2I_SCRIPTS_DIR` 查找包含 `WowTools/` 的父目录（默认 `/tmp/m2i-scripts`），也可直接指向已安装的 `addons` 目录：

```bash
export M2I_SCRIPTS_DIR="$HOME/Library/Application Support/Blender/5.3/scripts/addons"
```

## 2. `m2conv` CLI 参考

在仓库根目录（或任意目录指定绝对路径）执行：

```bash
PYTHONPATH=tools python3 -m m2conv.cli <command> ...
```

| 子命令 | 用法 | 说明 |
|---|---|---|
| `probe` | `probe <model.m2> [--json]` | 输出 M2 与同名 `00.skin` 的结构摘要（骨骼/顶点/挂点/贴图/子网格），加 `--json` 输出 JSON |
| `to-m2i` | `to-m2i <model.m2> <out.m2i>` | 读取 `.m2` 与同目录 `00.skin`，导出 m2i 8.1 文件 |
| `apply` | `apply <model.m2> <edited.m2i>` | 将编辑后的 `.m2i` **原地合并写回** `<model.m2>`（操作前请先备份原 `.m2`） |
| `diff` | `diff <orig.m2> <edited.m2> [--limit 10]` | 对比两份同源 M2 的顶点、骨骼、挂点差异 |
| `selftest` | `selftest <model.m2> <tmp.m2i>` | 执行 `M2 → m2i → 读回` 逻辑一致性自检 |
| `flyseq` | `flyseq <spec.json>` | 按 spec 把宿主不可达序列改造为 `Fly*` 动画，并围绕新序列重接翅膀扇动轨道 |
| `repair-anim-stand` | `repair-anim-stand <sources\|model.m2> [--apply] [--backup-dir DIR]` | 体检/修复 0x130 组头损坏与缺失的站立动画（`animID=0`）；默认只体检，`--apply` 就地修复（原件先备份到 `workspace/m2-repair-backup/`） |

> `to-m2i` 与 `apply` 均要求 `<model.m2>` 同目录下存在对应的 `<stem>00.skin`（例如 `Saber2Mount.m2` 对应 `Saber2Mount00.skin`）。

### `flyseq`：不可达序列改造为 `Fly*`

宿主 M2 里 `id ≥ 524` 的序列客户端永远取不到，可以改成 `Fly*`（`FlyForward` / `FlyBackward` 等）给飞行坐骑用。spec 键：

| 键 | 说明 |
|---|---|
| `host_m2` / `donor_m2` | 宿主（已嫁接完翅膀）与供体（提供扇翅关键帧）M2 路径 |
| `bone_map` | `{供体骨骼: 宿主骨骼}`，这些骨骼的旋转轨会被重建 |
| `default_anim` | 宿主内嵌序列缺省取用的供体动画 id |
| `anim_map` | `{宿主序列 id: 供体动画 id}`（支持 `"id:var"` 字符串） |
| `half_cycles` | 宿主序列 id 列表：改用供体循环的前半个周期（短循环只扇一次） |
| `repurpose` | `[{idx, id, src, [len], [speed]}]`：宿主第 `idx` 条序列改成动画 `id`，序列体克隆自第 `src` 条；`len` 覆写长度，`speed` 覆写 `moveSpeed`（`Fly*` 必须为 0，客户端按 `unitSpeed/moveSpeed` 缩放播放） |
| `backup` / `out_m2` | 可选：备份路径（**已存在则拒绝运行**，避免二次改写宿主）与输出路径（缺省原地写回宿主） |

```bash
PYTHONPATH=tools python3 -m m2conv.cli flyseq sources/mounts/XXX/xxx.flyseq.json
```

改造内容：序列记录、该索引上所有逐序列 pair 表条目（骨骼/颜色/贴图权重/挂点/事件等）、`ANIM_LOOKUP`（按客户端探测规则重建：`var==0` 记录、`id % nLut`、二次探测）；新增的旋转关键帧与 pair 表追加在文件尾部。

## 3. 使用 Blender 编辑模型

### 方式 A：GUI 交互编辑

1. 备份并转为 `.m2i`：
   ```bash
   cp path/to/model.m2 /tmp/model.orig.m2
   PYTHONPATH=tools python3 -m m2conv.cli to-m2i path/to/model.m2 /tmp/in.m2i
   ```
2. 打开 Blender：`File → Import → M2I (.m2i)` 导入 `/tmp/in.m2i`。
3. 在视口中调整挂点（`AttachNN` 空物体）、骨骼位置或顶点坐标/权重（注意遵守下方「能力边界」）。
4. 导出：`File → Export → M2I (.m2i)` 保存为 `/tmp/out.m2i`。
5. 写回并核验：
   ```bash
   PYTHONPATH=tools python3 -m m2conv.cli apply path/to/model.m2 /tmp/out.m2i
   PYTHONPATH=tools python3 -m m2conv.cli diff /tmp/model.orig.m2 path/to/model.m2
   ```

### 方式 B：无头 Blender 脚本编辑

适合批量修改或由 Agent 自动化执行。仓库已内置无头挂点位移与往返脚本 `tools/m2conv/tests/manual/e2e_blender_roundtrip.py`：

```bash
# 1) 备份并导出 m2i
cp path/to/model.m2 /tmp/model.orig.m2
PYTHONPATH=tools python3 -m m2conv.cli to-m2i path/to/model.m2 /tmp/in.m2i

# 2) 无头 Blender 导入、按 WoW 坐标位移挂点并导出（可传入多组 ATTACH_ID dx dy dz；不传则做零编辑往返）
M2I_SCRIPTS_DIR="$HOME/Library/Application Support/Blender/5.3/scripts/addons" \
blender --background --factory-startup \
    --python tools/m2conv/tests/manual/e2e_blender_roundtrip.py -- \
    /tmp/in.m2i /tmp/out.m2i 0 0.5 0.0 0.2

# 3) 写回并核对差异
PYTHONPATH=tools python3 -m m2conv.cli apply path/to/model.m2 /tmp/out.m2i
PYTHONPATH=tools python3 -m m2conv.cli diff /tmp/model.orig.m2 path/to/model.m2
```

编写自定义无头脚本时，在 `bpy` 中可直接调用插件模块函数：

```python
import sys
sys.path.insert(0, "/path/to/addons")  # 包含 WowTools/ 的目录

import bpy
import WowTools

WowTools.register()
WowTools.io_import_wow_m2i.DoImport("/tmp/in.m2i")
# ... 修改 bpy.data.objects 中的 AttachNN / Armature / Mesh ...
WowTools.io_export_wow_m2i.DoExport("/tmp/out.m2i")
```

## 4. Blender 场景约定与坐标换算

`WowTools` 导入/导出时依赖以下固定对象命名与层级：

| 元素 | Blender 对象类型与命名 | 说明 |
|---|---|---|
| 骨架根对象 | `ARMATURE`，名称必须为 **`Armature`** | 所有网格与挂点均为其子对象 |
| 骨骼 | `Bone%03d`（如 `Bone000`、`Bone122`） | 导出时从名称解析骨骼编号 |
| 挂点 | `EMPTY`，`Attach%02d`（如 `Attach00`、`Attach40`） | `parent_type = 'BONE'`，挂在对应 `BoneNNN` 下 |
| 子网格 | `MESH`，`Mesh%04d` | 通过自定义属性 `OriginalMeshIndex` 映射回原 `00.skin` 的 submesh |

**坐标轴换算**（`m2conv` 保持 WoW 模型空间不变，轴变换由 `WowTools` 在导入/导出时完成）：

- **WoW 模型空间**：`+X` 前向、`+Y` 左侧、`+Z` 向上
- **Blender 场景空间**：`+Y` 前向、`-X` 左侧、`+Z` 向上

因此要在脚本中对挂点 EMPTY 施加 WoW 空间位移 `(dx, dy, dz)`：

```python
att = bpy.data.objects[f"Attach{att_id:02d}"]
att.location.y += dx   # WoW +X（前）
att.location.x -= dy   # WoW +Y（左）
att.location.z += dz   # WoW +Z（上）
```

## 5. 写回策略与能力边界（v1）

`m2conv apply` 采用**就地补丁 + 尾部追加**策略：绝不搬移 M2 原有表，确保内嵌动画数据偏移保持有效。零编辑往返后原 `.m2` 字节级完全一致。

### 支持写回

- **顶点**：位置（`pos`）、绑骨权重与索引（`weights` / `bone_indices`）。已自动过滤 `WowTools` 导出器重归一化引起的 `±1` 权重舍入噪声（骨骼索引不变、权重和相等且各分量差 ≤ 1 时视为未改）。
- **骨骼**：`pivot`、`parent`、`flags`、`submesh_id`、`name_crc`。
- **挂点**：`bone`、`pos`。
  - 挂点 ID 集合未变化时：就地覆写原记录。
  - 挂点 ID 集合增删时：在文件末尾（EOF）重建挂点表与 lookup 表，并重指文件头 `0xF0` / `0xF8`（原有挂点的 20B `animate_attached` 轨道按 ID 原样保留，新增挂点填零；旧表字节留空不回收）。

### 不支持与注意事项

- **直接报错拒绝（`ApplyError`，不静默破坏）**：
  - 网格拓扑改动（任意 submesh 顶点数变化或三角面集合变化）。
  - 骨骼增删（骨骼总数变化或骨骼索引缺失/重复）。
  - Blender 去重合并了绑骨不同的原顶点。
- **不写回（沿用原 M2 数据）**：法线、UV、骨骼 `key_bone_id`、动画轨道（含位移/旋转/缩放轨）、材质/贴图/RenderFlags、`.skin` 文件、包围盒与碰撞体（若移动了顶点，`apply` 会输出 `0xA0` 包围盒过期警告）。
- **挂点缩放不可经 m2i 修改**：`WowTools` 导出器将 `Attachment.Scale` 硬编码为 `1.0`；涉及骨骼缩放轨（例如改骑手缩放）、动画组头或空 submesh `bone_count` 等二进制级修复请勿走 Blender，直接用专用脚本处理（组头/站立动画用 `m2conv repair-anim-stand`）。
- **挂点与骨骼 pivot 联动**：修改骑手主挂点 `att0`（`Attach00`）前后/上下位置时，请按实际需要核对所属骨骼 `pivot` 与 `CreatureModelData.dbc` 的 `MountHeight`。
- **无头清场踩坑**：在同一 Blender 进程中连续处理多个模型时，**不要调用 `bpy.ops.wm.read_factory_settings()`**，否则会清除 `WowTools` 注册的 RNA 属性（`wow_props` 等）；应通过移除 data-block 清场，或每个模型单独起一个 `blender --background --factory-startup` 进程。

## 6. 测试与验证

运行 `m2conv` 单元测试（与 CI `tools` job 一致；本地存在 `sources/` 时自动加跑真实坐骑集成用例）：

```bash
python3 tools/m2conv/tests/test_m2conv.py
# 或
python3 -m pytest tools/m2conv/tests -q
```

单模型快速往返自检（不启动 Blender）：

```bash
PYTHONPATH=tools python3 -m m2conv.cli selftest path/to/model.m2 /tmp/check.m2i
```
