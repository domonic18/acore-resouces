---
name: triage-mount-crash
description: >
  系统排查 WoW 3.3.5a 客户端坐骑崩溃（ERROR #132 / INT_DIVIDE_BY_ZERO / 登录即崩）：
  先排除旧包与残留高号补丁假回归、按需清理 acore_characters.character_aura 永久骑乘光环
  解锁登录循环、从 Crash.dmp/Crash.txt 双路夹逼锁定涉事模型、扫描 6 大已实证 M2/skin/DBC
  崩溃红线并结合全语料离群点定案，给出修复与防假阳性复验闭环。
argument-hint: <Crash.dmp/Crash.txt路径或mount-id> [--unlock <角色名或guid>]
allowed-tools: [Read, Bash, Grep, Glob]
model: sonnet
---

# /triage-mount-crash

把 3.3.5a 客户端坐骑崩溃的排查收束成固定闭环：**排旧包 → 解登录死循环 → 锁涉事模型 → 扫 6 大已知红线 → 必要时反汇编三证合一 → 复验闭环**。

## 执行流程

### 0. 先排「跑在旧包 / 残留高号补丁」假回归（最优先）

很多「修完仍然崩溃」实际上是客户端加载了旧补丁或磁盘残留的 `patch-zhCN-6/7/8/9.mpq`（正式补丁统一 5 号；MPQ 同路径按大号覆盖小号，无任何报错）。动代码前先核对 Windows 客户端与本地现役 dist：

```bash
# 本地现役 dist 指纹
LOCAL_MPQ=$(ls workspace/dist/*/patch-zhCN-5.mpq)
shasum -a 256 "$LOCAL_MPQ"
stat -f "%z bytes  %N" "$LOCAL_MPQ"

# Windows 测试机补丁清单与 SHA256
ssh win 'powershell -NoProfile -Command "[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); Get-ChildItem \"E:\魔兽世界\_classic_\Data\zhCN\patch-zhCN-*.mpq\" | Select-Object Name,Length,LastWriteTime; if (Test-Path \"E:\魔兽世界\_classic_\Data\zhCN\patch-zhCN-5.mpq\") { (Get-FileHash \"E:\魔兽世界\_classic_\Data\zhCN\patch-zhCN-5.mpq\" -Algorithm SHA256).Hash }"'
```

- 若存在 `patch-zhCN-6/7/8/9.mpq` 或 5 号包 SHA256 与本地不一致，直接先走 `/deploy-mount-test --client-only` 清理并重测。

### 1. 若「登录即崩」：清理 `acore_characters.character_aura` 解锁

骑乘光环 `maxDuration = -1` 永久落库；坏坐骑未下马即崩溃会导致角色每次登录渲染瞬间再崩。

> **注意库名**：`character_aura` 位于 **`acore_characters`**（不在 `acore_world`！）；凭据从 `~/Workspace/acore-deploy/.env` 的 `AC_CHARACTER_DATABASE_INFO` 动态解析，严禁硬编码密码。

```bash
# 查询指定角色当前挂着的光环（确认 guid 与坏坐骑 spell ID）
python3 - "<角色名>" <<'PY'
import os, pathlib, subprocess, sys

char_name = sys.argv[1]
env_path = pathlib.Path.home() / "Workspace" / "acore-deploy" / ".env"
info = None
for line in env_path.read_text(encoding="utf-8").splitlines():
    if line.strip().startswith("AC_CHARACTER_DATABASE_INFO="):
        info = line.split("=", 1)[1].strip().strip('"').strip("'")
        break
if not info:
    sys.exit("未找到 AC_CHARACTER_DATABASE_INFO")

_host, _port, user, password, db = info.split(";", 4)
sql = (
    f"SELECT c.guid, c.name, a.spell, a.maxDuration, a.remainTime "
    f"FROM characters c JOIN character_aura a ON c.guid = a.guid "
    f"WHERE c.name = '{char_name.replace(chr(39), chr(39)*2)}' AND a.maxDuration = -1;"
)
res = subprocess.run(
    ["docker", "exec", "-i", "-e", "MYSQL_PWD", "acore-mysql",
     "mysql", "-h127.0.0.1", f"-u{user}", "--default-character-set=utf8mb4", db, "-e", sql],
    capture_output=True, text=True, check=True, env={**os.environ, "MYSQL_PWD": password},
)
print(res.stdout)
PY
```

确认致崩法术 ID 后，仅删除该条坐骑光环（先让角色处于离线状态，不要误删其他光环或测试角色其余数据）：

```sql
DELETE FROM acore_characters.character_aura WHERE guid = <guid> AND spell = <致崩骑乘法术ID>;
```

### 2. 双路夹逼锁定涉事 M2 模型

从 Windows 测试机获取最新崩溃报告与转储（`E:\魔兽世界\_classic_\Errors\`）：

```bash
ssh win 'powershell -NoProfile -Command "[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); Get-ChildItem \"E:\魔兽世界\_classic_\Errors\" | Sort-Object LastWriteTime -Descending | Select-Object -First 6 Name,Length,LastWriteTime"'
```

把最新 `.txt` 和 `.dmp` 拉到 `/tmp/crash/` 后执行双路定位：

1. **路径 A（加载瞬间崩溃，最有效）**：
   ```bash
   strings -a -n 6 /tmp/crash/<Crash.dmp> | grep -i '\.m2' | sort -u
   ```
   模型加载瞬间崩溃的 minidump 中通常恰好出现正在加载的那条 `.m2` 路径（服务端日志无记录，因为崩在加载瞬间连 CMSG 都来不及发）。
2. **路径 B（销毁 / 切换坐骑崩溃，dump 无 `.m2` 串）**：
   - 查 `acore_characters.character_aura` 中最后挂上的坐骑光环；
   - 对照 `~/Workspace/acore-deploy/logs/Server_*.log` 崩溃前数秒的 `CanUseItem` / 施法日志；
   - **重要**：切换销毁路径崩溃时，真凶往往不是「刚点的那只」，而是**「上一个成功绑定时写入垃圾指针的坐骑」**（如粒子索引越界导致销毁 `Release` 读垃圾虚表）。

### 3. 扫描 6 大已实证崩溃红线（全语料离群点对照）

先用以下 6 项已知致命签名对涉事模型体检（全语料对比时，**唯一或极少数离群文件几乎就是真凶**）：

| # | 崩溃红线 | 典型崩溃特征 | 检验条件 | 最小修复配方 |
|---|---|---|---|---|
| 1 | **`nVertices > 65535`** | 召唤即崩（3.3.5 u16 顶点索引上限） | M2 头 `0x3C` `nVertices > 65535` | 核对所有 `.skin` 联合引用的最大顶点下标；若未超 65535，把头 `0x3C` 下调为实际引用数（0024 实证 `113766 → 36987`） |
| 2 | **`.skin` submesh `bone_count == 0`** | `INT_DIVIDE_BY_ZERO`（`Wow.exe+0x436A90` / `0x837A90`） | 任意 submesh（含 `vc==0 && ic==0` 空段）`bone_count == 0` | 把空 section `+12` 处 u16 `0 → 1`（空段不画三角形，零风险；0024 实证 `252×4` 处） |
| 3 | **粒子纹理索引越界** | `0x47BF7C`（bind `RefAdd`）或 `0x47BF3E`（销毁 `Release`）；**同字节既成功也崩溃** | M2 头 `0x128/0x12C` 粒子表（stride `0x1DC`），`u16@+0x16 >= nTextures` | 把 `+0x16` 改为合法纹理下标（如 `0`；#266 实证 `1056 → 0`） |
| 4 | **`0x130` 组头损坏 / 缺 Stand (`animID==0`)** | `0x836A41` 空指针 / `0x832CF0` 读 `record[0xFFFF]` 越界 | `globalFlags & 0x8` 时 `0x130` 组头非 `(2, o88-4)` 或动画表查不到 `animID==0` | `PYTHONPATH=tools python3 -m m2conv repair-anim-stand sources` 体检并用 `--apply` 修复 |
| 5 | **外部 `.anim` 偏移越界** | `0x832CF0` 读越界（`0xC0000005`） | 动画记录 `count(+0x0C) == 0` 且 `<stem><animID:04d>-00.anim` 存在时 `ofs(+0x04) >= anim_size` | 将损坏的 `.anim` 改名 `.anim.bak` 排除出 MPQ 后整包重建（客户端只读 `-00.anim`，忽略 `_00.anim`） |
| 6 | **DBC ID 非升序 / 载具表不同源** | 召唤查不到模型或载具挂件上车除零 | `Spell/CDI/CMD/Vehicle/VehicleSeat.dbc` 主键未严格升序，或 MPQ 缺载具 4 表 | 检查 `patch build` 写出排序与 `_mpq.py` 载具 4 表打包逻辑 |

一键扫描红线 1、2、3、5（传单个 `.m2` 路径，或不传参数扫全 `sources/mounts/` 语料对照）：

```bash
python3 - "${1:-sources/mounts}" <<'PY'
import struct, sys
from pathlib import Path

target = Path(sys.argv[1])
m2_files = [target] if target.is_file() else sorted(target.rglob("*.m2"))

hits = {"verts": [], "skin_bc0": [], "particle_tex": [], "ext_anim": []}

for p in m2_files:
    data = p.read_bytes()
    if len(data) < 0x138 or data[:4] != b"MD20":
        continue

    n_anim, ofs_anim = struct.unpack_from("<II", data, 0x1C)
    n_verts = struct.unpack_from("<I", data, 0x3C)[0]
    n_tex = struct.unpack_from("<I", data, 0x50)[0]
    n_part, ofs_part = struct.unpack_from("<II", data, 0x128)

    # 红线 1: nVertices > 65535
    if n_verts > 65535:
        hits["verts"].append((str(p), n_verts))

    # 红线 2: .skin submesh bone_count == 0（SKIN 头 0x1C 为 submesh 表）
    for skin in sorted(p.parent.glob(f"{p.stem}0?.skin")):
        sd = skin.read_bytes()
        if len(sd) < 48 or sd[:4] != b"SKIN":
            continue
        n_sub, ofs_sub = struct.unpack_from("<II", sd, 0x1C)
        bc0 = 0
        for i in range(n_sub):
            off = ofs_sub + i * 48
            if off + 48 > len(sd):
                break
            bone_count = struct.unpack_from("<H", sd, off + 12)[0]
            if bone_count == 0:
                bc0 += 1
        if bc0:
            hits["skin_bc0"].append((str(skin), bc0, n_sub))

    # 红线 3: 粒子纹理索引 >= nTextures
    for i in range(n_part):
        off = ofs_part + i * 0x1DC
        if off + 0x1DC > len(data):
            break
        tex_idx = struct.unpack_from("<H", data, off + 0x16)[0]
        if tex_idx >= n_tex:
            hits["particle_tex"].append((str(p), i, f"0x{off+0x16:x}", tex_idx, n_tex))

    # 红线 5: 无内嵌数据的外部 .anim 偏移越界
    for i in range(n_anim):
        off = ofs_anim + i * 64
        if off + 64 > len(data):
            break
        anim_id, sub_id = struct.unpack_from("<HH", data, off)
        anim_ofs = struct.unpack_from("<I", data, off + 0x04)[0]
        in_count = struct.unpack_from("<I", data, off + 0x0C)[0]
        if in_count == 0:
            cand = p.parent / f"{p.stem}{anim_id:04d}-{sub_id:02d}.anim"
            if cand.is_file() and anim_ofs >= cand.stat().st_size:
                hits["ext_anim"].append((str(p), cand.name, anim_ofs, cand.stat().st_size))

for k, items in hits.items():
    print(f"=== {k}: {len(items)} 处命中 ===")
    for row in items[:30]:
        print(" ", row)
PY

# 同步体检红线 4（0x130 组头 + Stand 动画）
PYTHONPATH=tools python3 -m m2conv repair-anim-stand sources
```

> 校验 MPQ 包内修复效果时注意：`patch build` 的闭包只打包 DBC `model_name` 对应的主模型系文件；同目录中无 DBC 引用的残留子模型来自 patch-5 基线铺底，客户端永不加载，校验只看主模型系文件。

### 4. 新签名深度取证（6 大红线均未命中时）

必须遵守以下反汇编与取证红线，避免重踩历史假阳性坑：

1. **勿信 `Crash.txt` 故障点寄存器反推外层循环**：`Crash.txt` 记录的是**最内故障函数**的寄存器值（例如 `SwapMember` 会用 `mov esi, ecx` 覆盖 `esi`，`RefAdd` 也有独立 `ebp`）。必须从 minidump 栈段回溯外层调用者（如 bind 循环返回地址 `0x838581` / `0x833EEE`），用外层帧局部变量核对对象基址，数据一律以与磁盘一致的容器字节为准。
2. **「同字节既成功也崩溃」≠ 非文件缺陷**：该现象往往意味着「文件字段越界读到堆内存，落点偶发可写地址时静默成功、落到不可写页或销毁时释放虚表崩溃」（#266 粒子索引越界即此）。
3. **Capstone 反汇编规则**：使用 `uv run --with capstone python`（系统 python3 无 capstone），且必须**从函数入口线性反汇编**（中途起始会指令错位）。
4. **三证合一才定案**：非确定性崩溃极易出现「改一次恰好没崩」的连续假阳性。新根因必须同时满足：
   - ① 崩溃包 vs 正常包字节 diff；
   - ② 全语料对照（确认涉事文件是离群点，且已知健康坐骑均不触发）；
   - ③ `Wow.exe` 反汇编语义闭环解释全部崩溃点（含加载点与销毁点）。

### 5. 修复、重新部署与防假阳性复验

1. 修改任何 `.m2` / `.skin` / `.anim` 源文件前，**先备份原件**到 `/tmp/<文件名>.orig` 并记录原始 SHA256。
2. 跑 `/verify-model mount <mount-id>` 确认未引入新问题。
3. 走 `/deploy-mount-test <mount-id>` 全量重建并按单槽位策略同名覆盖为 `patch-zhCN-5.mpq`（**严禁另存 6/7/8/9 号**）。
4. **实机复验必须覆盖两项**，才允许把坐骑重新标为 `passed`：
   - 连续多次与其他坐骑来回切换召唤 / 下马（验证加载与销毁双路径）；
   - 保持该坐骑骑乘光环小退并重新登录（验证带永久光环重登不崩）。
5. 复验定案后，把根因、修复偏移与批次记录写入该坐骑 YAML 的 `notes`。
