---
name: deploy-mount-test
description: >
  坐骑改动后的全链路测试部署闭环：按现役 workspace/dist 权威任务清单全量重建补丁
  （patch build --force）→ 按单槽位策略发布为 patch-zhCN-5.mpq（同名覆盖旧 5；publish 自动归档旧 dist
  到 dist-superseded/） →
  同步 DBC/SQL 到本地 acore-deploy 测试服并重启 ac-worldserver → 推送 MPQ 到
  Windows 测试客户端（ssh win），清理残留高号补丁并做 SHA256/字节数核对。
argument-hint: <mount-id> [--sql-only | --client-only | --skip-win]
allowed-tools: [Read, Bash, Grep, Glob]
model: sonnet
---

# /deploy-mount-test

把坐骑的 YAML / M2 / `.skin` / DBC / SQL 改动一次性推送到**本地测试服 + Windows 测试客户端**，彻底杜绝「代码改了、客户端还跑在旧补丁或高号残留包上」的无效测试。

## 硬规则（先读这里）

1. **单槽位 `patch-zhCN-5.mpq` 策略（2026-12-29 改定；`--start-number` 对 6–9 硬拒绝）**：所有正式发布与调试复验一律全量重建并以 `patch-zhCN-5.mpq` 同名覆盖（产物以旧 5 号全量包整包打底，自足）。客户端残留的高号包（`patch-zhCN-6/7/8/9.mpq`）会静默压住 5 号，推送前先删。
2. **权威任务清单来源**：全量重建的任务列表必须取自当前现役 `workspace/dist/<批次>/manifest.json` 的 `jobs`（新坐骑再并入），**严禁扫 `ls workspace/patch-jobs/`**（里面混有已剔除或搁置的任务）。
3. **构建/发布并发互斥**：同一时间只能由一个会话执行 `patch build`、`patch publish`、`ac-worldserver` 重启和 Windows 推送；执行前确认无其他同类进程在跑。
4. **凭据零硬编码**：测试服 SQL 导入一律从 `~/Workspace/acore-deploy/.env` 的 `AC_WORLD_DATABASE_INFO` 动态解析，严禁把密码写进命令历史日志、文档或脚本。
5. **不静默强杀游戏**：若 Windows 测试机 `Wow.exe` 正在运行并锁定 `patch-zhCN-5.mpq`，先提醒用户退出客户端再覆盖（仅在用户明确允许时才结束进程）。

## 参数说明

- `<mount-id>`：本次改动的坐骑编号（如 `24`、`266`），用于确保任务存在、定位要导入的 SQL 文件并打印验收 GM 命令；不传时按现役清单全量重发。
- `--sql-only`：仅把指定坐骑最新 SQL 导入测试服并重启 `ac-worldserver`（不重建/发布 MPQ，不推 Windows）。
- `--client-only`：跳过重建与服务端同步，只把现役 `workspace/dist/*/patch-zhCN-5.mpq` 推送并校验到 Windows 客户端。
- `--skip-win`：只做构建、单槽位发布与测试服同步，不推送 Windows 客户端。

## 执行流程

### 0. 前置检查

1. **确认任务存在**：若传入 `<mount-id>` 且 `workspace/patch-jobs/mount_<id:04d>/job.json` 不存在，先创建：
   ```bash
   uv run --project backend python -m app.cli patch export --type mount --id <mount-id>
   ```
   命令内置补丁预检：error 级问题（关联不一致 / ID 重复 / 必填缺失 / 资产缺失）会拒绝创建并
   退出码 4——先修 YAML 再重跑；确认某条 error 无碍时才加 `--force`，不要默认带。
2. **确认静态审计通过**：本次改动的坐骑应已通过 `/verify-model mount <mount-id>`（至少层 A 无 error）。
3. **核对现役 dist 批次**（正常只应有 1 个批次目录）：
   ```bash
   ls -la workspace/dist/
   ```
   若超过 1 个目录，先停下来向用户确认哪个是权威批次，再继续。

### 1. 按权威清单全量重建补丁（`--sql-only` / `--client-only` 时跳过）

从现役 `workspace/dist/<当前批次>/manifest.json` 读取 `jobs`（若本次坐骑尚未在清单中则并入），执行全量 `--force` 构建：

```bash
python3 - <<'PY'
import glob, json, subprocess, sys

manifests = sorted(glob.glob("workspace/dist/*/manifest.json"))
if len(manifests) != 1:
    sys.exit(f"期望 workspace/dist/ 只有 1 个现役 manifest，实际找到 {len(manifests)}: {manifests}")

jobs = list(json.loads(open(manifests[0], encoding="utf-8").read()).get("jobs", []))
extra_job = None  # 若要新增坐骑，填 "mount_XXXX"
if extra_job and extra_job not in jobs:
    jobs.append(extra_job)

cmd = ["uv", "run", "--project", "backend", "python", "-m", "app.cli", "patch", "build", "--force"]
for j in jobs:
    cmd += ["--jobs", j]
print(f"构建任务数: {len(jobs)}，基线 manifest: {manifests[0]}")
subprocess.run(cmd, check=True)
PY
```

记录输出中的：
- 新批次名（`workspace/mpq/<新批次>/patch-mounts.mpq`）
- 本次改动坐骑生成的 SQL 路径（`data/sql/azerothcore-updates/mounts/...`）

### 2. 单槽位发布为 `patch-zhCN-5.mpq`（自动归档旧 dist；`--sql-only` / `--client-only` 时跳过）

`patch publish` 不自动续接编号：缺省 `--start-number 5` 就是最终编号（6–9 硬拒绝），dist 里编号 ≥ 5 的旧批次由发布流程**自动归档**到 `workspace/dist-superseded/`（回滚点，`patch clean` 只留最近 2 份；首次发 5 号会把切换前的 6 号现役批次归档，属预期），**不要再手工 `mv`**。

```bash
# 必传 --batch <新批次>：未发布批次多于一个时后端直接拒绝，避免扫进历史调试目录
uv run --project backend python -m app.cli patch publish --batch <新批次>
```

- **失败回滚**：行保全校验在归档之前执行——若报错且输出未出现「已归档旧批次」，dist 未被动过，直接修复后重发；若已归档后续步骤失败（dist 缺 `patch-zhCN-*.mpq`），立刻恢复旧批次避免玩家下载页空白：
  ```bash
  mv "workspace/dist-superseded/<旧批次>" "workspace/dist/<旧批次>"
  ```
- **记录本地指纹**（用于步骤 4 与 Windows 对账）：
  ```bash
  LOCAL_MPQ="workspace/dist/<新批次>/patch-zhCN-5.mpq"
  shasum -a 256 "$LOCAL_MPQ"
  stat -f "%z bytes  %N" "$LOCAL_MPQ"
  ```

### 3. 同步测试服 DBC、导入 SQL 并重启 `ac-worldserver`（`--client-only` 时跳过）

#### 3.1 同步 DBC（`--sql-only` 时跳过）

```bash
~/Workspace/acore-deploy/scripts/acore-update-dbc.sh
```

确认输出 `DBC files` 与源目录一致、`configs/dbc-version.json` 已刷新。

#### 3.2 导入坐骑 SQL 到本地测试服 `acore_world`

> 本机 `patch db-apply` / `acore-update-db.sh` 不可用（db-import 镜像缺失），改为直接解析 `~/Workspace/acore-deploy/.env` 里的 `AC_WORLD_DATABASE_INFO`（`host;port;user;password;database`）导入到本机 `acore-mysql` 容器（物理隔离，不影响生产服）。

```bash
SQL_FILE="data/sql/azerothcore-updates/mounts/<目录>/<文件>.sql"

python3 - "$SQL_FILE" <<'PY'
import os, pathlib, subprocess, sys

sql_path = pathlib.Path(sys.argv[1])
if not sql_path.is_file():
    sys.exit(f"SQL 文件不存在: {sql_path}")

env_path = pathlib.Path.home() / "Workspace" / "acore-deploy" / ".env"
world_info = None
for line in env_path.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if line.startswith("AC_WORLD_DATABASE_INFO="):
        world_info = line.split("=", 1)[1].strip().strip('"').strip("'")
        break
if not world_info:
    sys.exit("未在 acore-deploy/.env 中找到 AC_WORLD_DATABASE_INFO")

_host, _port, user, password, db = world_info.split(";", 4)
# 密码经环境透传（-e MYSQL_PWD 不带值），不进 argv：argv 对同机进程可见（ps）
cmd = [
    "docker", "exec", "-i",
    "-e", "MYSQL_PWD",
    "acore-mysql",
    "mysql", "-h127.0.0.1", f"-u{user}", "--default-character-set=utf8mb4", db,
]
with sql_path.open("rb") as f:
    res = subprocess.run(cmd, stdin=f, capture_output=True, env={**os.environ, "MYSQL_PWD": password})
if res.returncode != 0:
    sys.exit(f"SQL 导入失败:\n{res.stderr.decode('utf-8', 'replace')}")
print(f"SQL 导入成功: {sql_path.name} -> {db}")
PY
```

#### 3.3 重启 `ac-worldserver` 并核对日志

```bash
docker compose -f ~/Workspace/acore-deploy/docker-compose.yml restart ac-worldserver
```

等待服务启动后检查日志，确认无 DBC 解析错、无 `vehicle_template_accessory` / `npc_spellclick_spells` 报错，并可见世界服就绪：

```bash
docker logs --tail 80 ac-worldserver
```

可选核对入库一致性：

```bash
uv run --project backend python -m app.cli verify db
```

### 4. 推送 MPQ 到 Windows 测试客户端并校验（`--sql-only` / `--skip-win` 时跳过）

测试客户端位于 `ssh win`（`~/.ssh/config` 已配置 `Host win`）：`E:\魔兽世界\_classic_\Data\zhCN\patch-zhCN-5.mpq`。

#### 4.1 检查游戏进程与残留高号补丁

```bash
ssh win 'powershell -NoProfile -Command "[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); Get-Process Wow -ErrorAction SilentlyContinue | Select-Object Id,ProcessName; Get-ChildItem \"E:\魔兽世界\_classic_\Data\zhCN\patch-zhCN-*.mpq\" | Select-Object Name,Length,LastWriteTime"'
```

- 若 `Wow` 进程存在，先请用户退出游戏客户端，避免覆盖时报文件被占用。
- 若存在 `patch-zhCN-6.mpq` / `7.mpq` / `8.mpq` / `9.mpq`，先删除它们——高编号会压住我们的 5 号（保留官方 `patch-zhCN.MPQ`~`-4`，删了会丢游戏原有自定义物品的图标；旧 5 号直接被本次推送同名覆盖）：
  ```bash
  ssh win 'powershell -NoProfile -Command "[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); Remove-Item \"E:\魔兽世界\_classic_\Data\zhCN\patch-zhCN-[6789].mpq\" -ErrorAction SilentlyContinue -Verbose"'
  ```

#### 4.2 经 ASCII 临时路径传输并校验 SHA256

**不要把含中文的远端路径直接传给 `scp`**（容易触发字符编码错位），先传到 ASCII 路径，校验哈希后再覆盖目标：

```bash
LOCAL_MPQ="workspace/dist/<新批次>/patch-zhCN-5.mpq"
LOCAL_SHA=$(shasum -a 256 "$LOCAL_MPQ" | awk '{print toupper($1)}')

scp "$LOCAL_MPQ" win:C:/Users/deadwalk/p5.tmp

ssh win "powershell -NoProfile -Command \"[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); \$h=(Get-FileHash 'C:\Users\deadwalk\p5.tmp' -Algorithm SHA256).Hash; Write-Output ('REMOTE_SHA=' + \$h); if (\$h -ne '$LOCAL_SHA') { throw 'SHA256 mismatch' }; Move-Item -Force 'C:\Users\deadwalk\p5.tmp' 'E:\魔兽世界\_classic_\Data\zhCN\patch-zhCN-5.mpq'; Get-Item 'E:\魔兽世界\_classic_\Data\zhCN\patch-zhCN-5.mpq' | Select-Object Name,Length,LastWriteTime\""
```

#### 4.3 清理客户端缓存（改了物品/法术/NPC 名称或属性时）

仅改 M2 模型/贴图/挂点无需清 WDB；若改了 `item_template`、`creature_template` 或 `Spell.dbc` 文本/图标，提醒用户（或确认后经 SSH）删除 `E:\魔兽世界\_classic_\Cache\WDB\zhCN\` 后再启动游戏。

## 输出汇总模板

完成部署后，向用户简明汇报：
- **补丁批次**：`<新批次>`（含 N 个任务），`patch-zhCN-5.mpq` 字节数与 SHA256 前 12 位（本地 = 远端）
- **测试服状态**：DBC 同步结果、已导入 SQL 文件、`ac-worldserver` 启动日志核对
- **Windows 客户端**：目标路径已更新、无 `patch-zhCN-6/7/8/9.mpq` 残留、是否需要清缓存
- **验收 GM 命令**：从坐骑 YAML 读出的 `.additem <item_id>` / `.learn <spell_id>`

## 失败处理

| 现象 | 原因与处理 |
|------|-----------|
| `patch publish` 报「待发布批次多于一个」或编号被拒 | 漏传 `--batch`（历史调试批次还在 `workspace/mpq/`）或 `--start-number` 给了 >5 / >9；显式传 `--batch <新批次>`（编号缺省 5），历史批次用 `patch clean` 清理 |
| `patch publish` 报「归档目录已存在同名批次」 | `dist-superseded/` 里有残留同名目录；确认无用后删除/改名再发（dist 未被动过） |
| `patch publish` 报行保全校验失败 | 新包 DBC 少了客户端基线行；校验在归档之前，dist 未被动过，检查 `jobs` 清单是否遗漏或 `data/wow-dbc` 缺失自定义行；若输出已出现「已归档旧批次」才需把旧批次从 `dist-superseded/` 移回 `dist/` |
| Windows `Move-Item` 报文件被占用 | `Wow.exe` 未退出；请用户关闭游戏后重跑 `Move-Item` 与校验 |
| `ssh win` 连接超时 | 测试机休眠或 IP 变动；核对 `~/.ssh/config` 的 `Host win` 并让用户唤醒测试机，或告知玩家直接从资源系统「补丁下载」页下载最新 `patch-zhCN-5.mpq` |
| 服务端进游戏看不到新坐骑/载具无效 | 核对 SQL 是否真正导入（`verify db`）且 `ac-worldserver` 已在导入**之后**重启 |
