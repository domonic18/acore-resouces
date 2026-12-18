---
name: verify-model
description: >
  离线验证模型资源（坐骑/小宠物/NPC），把「模型发白、贴图缺失、坐骑不出现、
  数据未落地、3.3.5a 客户端崩溃红线」等问题挡在游戏客户端之前。覆盖四层：
  verify mounts 静态闭包审计、verify db 测试服落地比对、preview 渲染链端到端检查
  （M2 元数据 → 文件流 → BLP 解码 → 前端代理）、以及 M2/.skin 客户端崩溃红线体检。
  改 YAML/DBC/SQL/M2/MPQ 后、补丁发布前必跑。
argument-hint: [mount|pet|npc] [resource-id-or-model-folder]
allowed-tools: [Read, Bash, Grep, Glob]
model: sonnet
---

# /verify-model

离线闭环验证模型资源，验证反馈周期远短于开 Windows 客户端。四层各挡一类问题：

| 层 | 工具 | 挡什么 | 适用类型 |
|----|------|--------|----------|
| A 静态闭包审计 | `verify mounts` CLI | 白模、贴图缺失、模型链断裂 | **仅 mount** |
| B 落地比对 | `verify db` CLI | SQL/DBC 改动没真正进测试服 | **仅 mount** |
| C 渲染链 E2E | preview API + curl | 元数据损坏、文件流断裂、贴图解不出来 | mount / pet / npc |
| D 崩溃红线体检 | `m2conv` + 红线扫描 | 顶点数超限、skin 除零、粒子纹理越界、`0x130` 组头/Stand 缺失、外部 `.anim` 越界 | mount / pet / npc |

## 执行流程

### 0. 前置：确认服务在运行

后端 `:8000`、前端 Vite `:5173` 由**用户**启动（不要自己起服务）。先探测：

```bash
curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/api/system/health 2>/dev/null
curl -s -o /dev/null -w "%{http_code}" http://localhost:5173/ 2>/dev/null
```

没起就告诉用户启动命令（backend: `cd backend && uv run uvicorn app.main:app --port 8000`；web: `cd apps/web && npm run dev`），只跑层 A/B，层 C 等服务可用。

### 1. 层 A：静态闭包审计（仅 mount）

```bash
cd backend
uv run python -m app.cli verify mounts                  # 全量
uv run python -m app.cli verify mounts --id 466         # 单只
uv run python -m app.cli verify mounts --json           # 机读输出
```

审计链：YAML → CreatureModelData.ModelName → CreatureDisplayInfo(TextureVariation_1/2/3) → M2 贴图表(type 0 硬编码 / type 11,12,13 替换槽) → 模型目录 .blp。
退出码：0 = 无阻断问题，1 = 有阻断问题，2 = 校验过程失败。

### 2. 层 B：测试服落地比对（仅 mount）

```bash
cd backend && uv run python -m app.cli verify db
```

比对 YAML 声明的 `creature_template` / `creature_model_info` / `item_template` / `creature_template_model` 行是否真的在 `acore_world` 里。
退出码：0 = 全部落地，1 = 有缺失，2 = 数据库不可用（docker 测试服没起）。

### 3. 层 C：渲染链端到端（mount / pet / npc 通用）

对每只待验证资源，取 `data/resources/{mounts|pets|npcs}/` 下 YAML 的 `model_folder`，依次打：

```bash
# C1 模型元数据（resource_type 可省略，服务端按 mounts/pets/npcs 目录自动探测）
curl -s "http://localhost:8000/api/preview/model/<model_folder>" | python3 -m json.tool
```

检查点：`status=available`（否则 skin_missing/not_found）、`partial=false`、
`vertices_count>0`、`animations_count>0`、`skin_files` 非空、`textures` 无空文件名的 type 0 槽。

```bash
# C2 M2 文件流 —— 路径必须是项目根相对完整路径（即 C1 返回的 main_m2 原样回传）
curl -s -o /tmp/v.bin -w "%{http_code} %{size_download}\n" \
  "http://localhost:8000/api/preview/m2/<model_folder>/file/<main_m2>"
head -c 4 /tmp/v.bin    # 必须是 MD20
```

检查点：HTTP 200；`size_download` == C1 的 `metadata.file_size`；魔数 `MD20`。
注意：传短路径（只有 folder 内相对路径）会 404——这是设计行为，`relative_path` 解析为 `project_root / raw`。

```bash
# C3 skin 文件流（路径取 C1 的 skin_files 原样值，抽 1 个即可）
curl -s -o /dev/null -w "%{http_code} %{size_download}\n" \
  "http://localhost:8000/api/preview/m2/<model_folder>/file/<skin_path>"

# C4 BLP 贴图解码（优先验 TextureVariation_1 引用的贴图；路径取 blp_files 原样值）
curl -s -o /tmp/v.img -w "%{http_code} %{content_type} %{size_download}\n" \
  "http://localhost:8000/api/preview/blp/<blp_path>"
file /tmp/v.img         # 期望 RIFF...Web/P
```

```bash
# C5 前端代理链（确认 Vite → backend 打通）
curl -s -o /dev/null -w "%{http_code}\n" "http://localhost:5173/api/preview/model/<model_folder>"
```

服务端全部通过后，**浏览器最终成像由用户确认**（不要自己开浏览器/截图），给 URL：
`http://localhost:5173/preview/<mount|pet|npc>/<resource_id>`

### 4. 层 D：M2 / `.skin` 客户端崩溃红线体检（新导入 / 改模型 / 发布前必跑）

仅跑层 A/C 只能拦截白模和解析失败，拦不住 3.3.5a 客户端运行期崩溃（如 0024 顶点数超限与 `bone_count==0`、#266 粒子纹理索引越界）。对主 `.m2` 及其同名 `0?.skin` 必查以下 5 条红线（全部应为 0 命中）：

1. **`nVertices <= 65535`**（M2 头 `0x3C`）：3.3.5 u16 顶点索引上限；
2. **`.skin` submesh `bone_count > 0`**（每个 48B submesh `+12` 处 u16）：哪怕是 `vc==0 && ic==0` 的空段，`bone_count == 0` 也会在加载 skin 时触发 `INT_DIVIDE_BY_ZERO`（`Wow.exe+0x436A90`）；
3. **粒子发射器纹理索引 `< nTextures`**（M2 头 `0x128/0x12C`，stride `0x1DC`，`u16@+0x16`）：越界会导致 `0x47BF7C`/`0x47BF3E` 读堆垃圾（表现为同字节既成功也崩溃）；
4. **`0x130` 组头完好且存在 Stand 动画（`animID == 0`）**：`PYTHONPATH=tools python3 -m m2conv repair-anim-stand sources`；
5. **外部 `.anim` 偏移不越界**：动画记录 `count(+0x0C) == 0` 且 `<stem><animID:04d>-00.anim` 存在时，M2 记录 `ofs(+0x04) < anim_file_size`（客户端仅读 `-00.anim`，忽略 `_00.anim`）。

```bash
# 快速体检：m2conv 往返自检 + 红线 1/2/3/5 + 0x130/Stand 检查
PYTHONPATH=tools python3 -m m2conv.cli selftest "<main_m2>" /tmp/verify_selftest.m2i
PYTHONPATH=tools python3 -m m2conv repair-anim-stand sources

python3 - "<main_m2>" <<'PY'
import struct, sys
from pathlib import Path

p = Path(sys.argv[1])
data = p.read_bytes()
assert data[:4] == b"MD20", f"非 MD20 文件: {p}"
n_anim, ofs_anim = struct.unpack_from("<II", data, 0x1C)
n_verts = struct.unpack_from("<I", data, 0x3C)[0]
n_tex = struct.unpack_from("<I", data, 0x50)[0]
n_part, ofs_part = struct.unpack_from("<II", data, 0x128)

errors = []
if n_verts > 65535:
    errors.append(f"nVertices={n_verts} > 65535")
for skin in sorted(p.parent.glob(f"{p.stem}0?.skin")):
    sd = skin.read_bytes()
    if len(sd) >= 48 and sd[:4] == b"SKIN":
        n_sub, ofs_sub = struct.unpack_from("<II", sd, 0x1C)
        bc0 = sum(
            1 for i in range(n_sub)
            if ofs_sub + i * 48 + 48 <= len(sd)
            and struct.unpack_from("<H", sd, ofs_sub + i * 48 + 12)[0] == 0
        )
        if bc0:
            errors.append(f"{skin.name}: {bc0}/{n_sub} submesh bone_count==0")
for i in range(n_part):
    off = ofs_part + i * 0x1DC
    tex_idx = struct.unpack_from("<H", data, off + 0x16)[0]
    if tex_idx >= n_tex:
        errors.append(f"particle[{i}] tex_idx={tex_idx} >= nTextures={n_tex} (@0x{off+0x16:x})")
for i in range(n_anim):
    off = ofs_anim + i * 64
    anim_id, sub_id = struct.unpack_from("<HH", data, off)
    anim_ofs = struct.unpack_from("<I", data, off + 0x04)[0]
    in_count = struct.unpack_from("<I", data, off + 0x0C)[0]
    if in_count == 0:
        cand = p.parent / f"{p.stem}{anim_id:04d}-{sub_id:02d}.anim"
        if cand.is_file() and anim_ofs >= cand.stat().st_size:
            errors.append(f"{cand.name}: ofs={anim_ofs} >= size={cand.stat().st_size}")

if errors:
    print("CRASH_REDLINE_FAIL:")
    for e in errors:
        print("  -", e)
    sys.exit(1)
print(f"CRASH_REDLINE_OK: {p.name} (verts={n_verts}, tex={n_tex}, particles={n_part})")
PY
```

> 命中任一红线即属阻断 error；修复配方与实机崩溃转储排查见 `/triage-mount-crash`。

### 5. 汇总报告

按资源逐只汇总：层 A error/warning 明细、层 B 缺失行、层 C 各环节状态、层 D 崩溃红线结果、
用户浏览器确认 URL。error 为 0 才算通过；有 error 时先修再验，别带着阻断问题进客户端。

## 判定规则（改审计逻辑或人工裁决时别踩）

- 只有**被 skin batch 引用**的贴图槽缺失才是 error；未引用的降为 warning。
  引用链：skin batch.textureLookup（第 9 个 uint16，字节偏移 16）→ M2.textureLookups → M2.textures。
- type 11/12/13 替换槽：CreatureDisplayInfo 的 `TextureVariation_N` 优先；槽空时回退 M2 自带文件名；两者都空才算问题。
- .blp 存在性检查走**大小写不敏感**目录索引（客户端大小写不敏感、本地文件系统敏感）。
- 同模型 + 不同贴图变体 = 合法（项目规则：新坐骑用贴图变体区分）；同模型可分给多只资源，不算冲突。
- 审计引擎已用 ground truth 校验：`brontosaurusmount.m2`（贴图槽被清空）判 error、`brontosauruspack.m2`/`brontosaurus.m2` 判干净 → 「被引用的 type 0 槽文件名为空」= 真白模，判定可信。
- **「已在库里」≠「功能已上线」**：`creature_template.VehicleId` 悬空时 AC `CreateVehicleKit` **静默返回 false**、日志无提示 → 多人骑乘必须显式核对 vehicle 块 + `vehicle_template_accessory` / `npc_spellclick_spells` 行。
- 改已构建过的资源必须 `patch build --force`：SQL 生成按 `item_template.entry` 去重，已存在的会整只跳过；不加 force DBC 记录也会冲突。

## 已知边界

- 层 A/B 当前**仅支持 mount**（`app/cli/verify.py` 只接 `list_resources("mount")`）；pet/npc 跑层 C/D，审计服务扩展前不要假装能审计。
- `patch db-apply` 本机不可用（db-import 镜像构建失败）→ SQL 导入请用 `/deploy-mount-test`（自动解析 `~/Workspace/acore-deploy/.env` 经 `docker exec acore-mysql` 导入）。
- `acore_world.updates` 的 hash 不可信（本地重新生成即失配），**只有 `name` 列是「是否已导入」的可靠信号**。
- 本地没有 3.3.5a 原版文件清单 → 贴图引用指向原版资源时，无法区分「缺失」和「原版自带」，这类报缺失先核对是否原版路径再下结论。
- 层 C/D 读的是 `sources/` 原始文件（与 MPQ 打包同源），不能替代「MPQ 打包正确性 + 客户端实际加载」两步——发布前仍要走 `mpqcli list` 抽查和用户客户端实测。
- 模型贴图槽损坏（type 0 名称被清零）的修复配方与不可修复案例（如 shreddermount.m2）见记忆 `project_mount_verification_loop.md`。
- SQL 文件头带 `-- Date:` 行，每次重建内容必变 → updates 表 hash 必失配，属预期现象，不是问题。

## 示例

```
/verify-model                        # 全部坐骑四层验证
/verify-model mount 466              # 单只坐骑全链路
/verify-model mount                  # 全量审计 + 抽样渲染链
/verify-model pet 12                 # 小宠物渲染链 + 崩溃红线（层 A/B 不支持，自动跑层 C/D）
```
