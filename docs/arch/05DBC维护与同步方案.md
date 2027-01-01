# DBC 维护职责迁移与同步方案

> **状态**：方案已落地。`patch` 命令组（export / build / publish / list / get / update / audit / delete / clean / db-apply / lineup / status）与 `dbc` 只读命令组（files / query / get / icon-id）均已实现（补丁制作统一由 Agent 经 CLI 执行；HTTP 面只读，Web 端查看任务 / 批次 / 报告）。分发站能力已并入本系统：发布落盘即上架，玩家经 `/api/dist/*` 下载；补丁分调试（`mode: staging`）/发布（`mode: production`）两类，只有 `patch build --release` 产出的发布批次可 `publish`（2026-12-18 起「转正」废止，见 §16.1），正式补丁基线自存于 `workspace/baseline/`（行保全与 DBC 合并不依赖挂载客户端卷，见 §十六）。落库走 `patch db-apply`（见 §6.2）。

## 一、背景与问题

历史项目中：

- `acore-resouces` 是资源管理系统，维护坐骑 / 宠物 / NPC 的 YAML 元数据，并生成 DBC/SQL 补丁。
- `acore-deploy` 是 AzerothCore 部署项目，曾通过 `wow-dbc/` 子模块维护原始 `.dbc` 文件，并通过 `scripts/acore-update-dbc.sh` 同步到 `data/dbc/`。
- `https://github.com/domonic18/wow-dbc.git` 是原始 DBC 仓库。

原始问题：`acore-deploy` 作为部署脚本仓库，不应该承担原始 DBC 文件维护职责。DBC 编辑应该与资源编辑在同一项目（`acore-resouces`）中完成，`acore-deploy` 只作为最终消费方。

## 二、目标

1. ✅ 将原始 DBC 文件的唯一真相源从 `acore-deploy` 迁移到 `acore-resouces/data/wow-dbc` 子模块。
2. ✅ 保持 `acore-deploy` 为纯部署消费方，不再维护 DBC 源文件。
3. ✅ 在 `acore-resouces` 中提供 DBC 编辑、补丁生成、向 `acore-deploy` 同步的完整工作流。
4. ✅ 输出可落地的维护方案文档到 `docs/arch/` 目录。

## 三、目录与仓库职责划分

```text
acore-resouces/                          # 资源与 DBC 编辑主仓库
├── data/
│   ├── resources/          # 坐骑/宠物/NPC YAML（真相源之一）
│   ├── mapping/            # 字段映射
│   ├── schemas/            # JSON Schema
│   ├── wow-dbc/            # ✅ wow-dbc 子模块：原始 DBC 真相源
│   │   └── src/dbc/*.dbc
│   └── sql/
│       └── azerothcore-updates/  # ✅ 软链接 → ${ACORE_SQL_UPDATES_DIR}
├── tools/
│   ├── wow-dbc-tool/       # 已有：DBC 读写 CLI 工具（子模块）
│   └── wow-mpq-cli/        # 已有：MPQ 打包 CLI 工具（子模块）
├── backend/app/
│   ├── patches/
│   │   ├── exporter/               # ✅ 补丁任务创建（写 job.json）
│   │   ├── mount_builder/          # ✅ DBC/SQL/MPQ 构建（包内 _*.py 只经 __init__ 门面）
│   │   ├── publisher.py            # ✅ 本地发布（workspace/dist/）
│   │   └── dist_site.py            # ✅ 本地分发站（发布即上架）
│   └── cli/patch/          # ✅ patch export/build/publish/lineup/status/list/get/update/audit/delete/clean/db-apply（Typer 子包）
├── workspace/
│   ├── patch-jobs/{job_id}/        # 运行时补丁任务（不入 Git）
│   ├── mpq/{timestamp}/            # 批次构建产物（调试补丁，/api/dist/debug/* 可下载）
│   ├── dist/{timestamp}/           # ✅ 正式补丁分发目录（发布落盘即上架，玩家下载真相源）
│   ├── dist-superseded/{batch}/    # ✅ 发布时自动归档的同号/高号旧批次（回滚点，保留最近 2 份）
│   ├── baseline/                   # ✅ 正式补丁基线快照（publish 滚动写入，见 §16.2）
│   └── reports/{timestamp}/        # 批次校验/审计报告
└── docs/arch/              # 维护方案文档

acore-deploy/               # 纯部署仓库
├── scripts/acore-update-dbc.sh   # 从 acore-resouces 同步
├── data/dbc/                     # 运行时 DBC（同步后使用）
└── configs/dbc-version.json      # 同步版本记录
```

### 3.1 为什么把 wow-dbc 子模块放在 `data/wow-dbc`

- DBC 是原始数据，不是可执行工具，放在 `data/` 语义正确。
- `tools/` 用于 `wow-dbc-tool`、`wow-mpq-cli` 等可执行子模块。
- `sources/` 已在 `.gitignore` 中，不适合放需要版本控制的子模块。
- `data/wow-dbc/src/dbc/*.dbc` 与 `acore-update-dbc.sh --local-path` 的目录结构自然对齐。

### 3.2 SQL 软链接机制

`data/sql/azerothcore-updates` 是一个软链接，指向 AzerothCore 部署目录下的世界数据库更新目录：

```bash
# 当前实例
data/sql/azerothcore-updates → /Users/deadwalk/Code/azerothcore-wotlk/modules/mod-custom-content/data/sql/db-world/updates
```

- 由 `ACORE_SQL_UPDATES_DIR` 环境变量配置（默认值见 `backend/app/core/config.py`）。
- `patch build` 生成的 SQL 会按坐骑写入此目录下的 `mounts/{id:04d}_{slug}/{id:04d}_mount_add.sql`（如需掉落另有 `{id:04d}_mount_loot.sql`）。
- **本机 worldserver 的 SQL 自动更新器是关闭的**：重启不会自动加载 updates 目录；落库走
  `patch db-apply`（见 §6.2），不可用时手工导入。
- 软链接断开时 `patch build` 会跳过 SQL 同步并记录 warning，但 DBC/MPQ 产物仍正常输出。

## 四、CLI 命令：`patch` 组（已实现）

所有命令通过 Typer 注册在 `backend/app/cli/patch/`（子包：`lifecycle.py` export/build/publish、`release.py` lineup/status/db-apply、`jobs.py` 任务查看/更新/删除、`workspace.py` clean），统一入口：

```bash
uv run --project backend python -m app.cli patch <command> [options]
```

| 命令 | 用途 | 关键参数 |
|------|------|---------|
| `patch export` | 为单个资源创建补丁任务；创建前先跑与 `GET /api/patches/preview` 同源的补丁预检，error 级问题拒绝创建（逐条打印，warning 只提示） | `--type`、`--id`；`--force`（放行 error 强制创建）；`--json`（结果带 `preflight`）；退出码 4 = 预检未过 |
| `patch build` | 调试构建：批量构建 DBC/SQL/MPQ，批次 `mode: staging`；SQL 只写 `workspace/patch-jobs/{job}/sql/`，不进模块 | `--all-requested` 或 `--jobs`（可重复或逗号分隔）；`--dry-run`；`--force`（已存在 DBC 记录按计划重写）；`--json` |
| `patch build --release` | 发布构建：按 YAML 发布阵容（`debug passed ∧ added testing/official`）重建发布区——模块 SQL 重生成、模块 `mounts/` 非阵容目录清理、wow-dbc 非阵容行修剪——并产出 `mode: production` 批次（[arch/06](./06坐骑调试与发布分层方案.md)） | `--dry-run`（结构化计划 `workspace/reports/release-plan-<时间>.json`，零写入）；`--accept-lineup-shrink`（预检「现役补丁 − 阵容」非空时确认收缩）；`--json`；退出码 3 = 预检未过 |
| `patch publish` | 发布到 `workspace/dist/`（落盘即上架）。**只接受 `mode: production` 批次**；调试批次与分层前无 `mode` 的历史批次一律拒绝（显式 `--batch` 也拒） | `--batch`（未发布的发布批次多于一个时必填）、`--start-number`（缺省 5，正式补丁统一占 5 号槽位、同名覆盖旧 5，6–9 硬拒绝，见 §16.3）、`--dry-run`、`--json` |
| `patch distro-push` | 推送 dist MPQ 到分发端（不可逆、对玩家可见） | `--all`、`--batch`、`--base-url`、`--api-key`（见 §十六） |
| `patch audit` | 查看批次审计报告 | `{job_id\|timestamp}`、`--json` |
| `patch delete` | 删除补丁任务记录 | `{job_id}`、`--yes`（默认二次确认，见 §十三） |
| `patch clean` | 清理任务与中间产物（默认 dry-run） | `--execute`、`--older-than N`、`--include-published`、`--include-jobs`（默认不含任务记录）、`--keep-latest N`（默认 1，见 §十三） |
| `patch db-apply` | 模块 SQL：对比仓库与线上 `updates` 并导入（默认 dry-run）。`--job mount_NNNN`：直连导入调试任务的 `sql/`（不登记 `updates`）；`--revert` 只执行各文件 DELETE 与 lootid 回填还原、文件倒序 | `--id`、`--job`、`--revert`、`--execute`、`--include-changed`、`--json`（见 §6.2） |
| `patch lineup` | 只读：列出发布阵容内外坐骑与判定依据 | `--json` |
| `patch status` | 只读：一只坐骑在哪一层——stage、所在批次 mode、是否在现役发布批次、测试服 SQL 是否已导入、DBC 行在工作区还是子模块 HEAD | `--id N`、`--json` |
| `patch list` | 分页列出补丁任务 | `--status`、`--type`、`--limit` |
| `patch get` | 查看单个补丁任务详情 | `{job_id}` |
| `patch update` | 更新任务状态 | `{job_id}`、`{status}` |

> `job_id` 当前实现为 `{resource_type}_{id:04d}`（如 `mount_0003`），不再带时间戳，便于幂等重跑。

### 4.1 推荐工作流

```bash
# 1. 校验资源
uv run --project backend python -m app.cli resource validate --type mount --id 3

# 2. 创建补丁任务（仅写 job.json，资源以 data/resources/ 真相源为准）
uv run --project backend python -m app.cli patch export --type mount --id 3

# 3. 调试构建（批次 mode=staging；SQL 写 workspace/patch-jobs/<job>/sql/，不进模块；
#    DBC 就地写 wow-dbc 工作区，不提交）
uv run --project backend python -m app.cli patch build --jobs mount_0003,mount_0004
uv run --project backend python -m app.cli patch db-apply --job mount_0003 --execute
#   调试不通过：patch db-apply --job mount_0003 --revert --execute（只跑 DELETE 与 lootid 回填还原）
#   实测通过：YAML 翻 debug_status=passed + added_status=testing（进发布阵容）

# 4. 发布构建：先看计划（零写入），再实跑；预检列出「现役补丁里有、阵容里没有」
#    的坐骑并中止，逐只确认后加 --accept-lineup-shrink 重跑
uv run --project backend python -m app.cli patch build --release --dry-run --json
uv run --project backend python -m app.cli patch build --release
#    → 模块 SQL / wow-dbc 工作区 / 模块 mounts/ 目录 == 发布阵容；
#      核对三棵树的 git 差异与 reports/release-<批次>.json 一致后提交

# 5. 发布（只接受 --release 产出的 production 批次；正式补丁统一 5 号槽位、同名覆盖旧 5，
#    dist 里的同号/高号旧批次自动归档到 dist-superseded/，详见 §16.2/§16.3）
uv run --project backend python -m app.cli patch publish --dry-run
uv run --project backend python -m app.cli patch publish

# 5b.（可选）推送外部分发站；系统内 dist 已是玩家下载终态
uv run --project backend python -m app.cli patch distro-push --batch {batch_dir}

# 6. 落库与部署（人工执行）
# - SQL：uv run --project backend python -m app.cli patch db-apply --execute
#   （经 acore-update-db.sh 导入并登记 updates 表；不可用时手工导入：
#   docker exec -i -e MYSQL_PWD acore-mysql mysql -h127.0.0.1 -uacore_test acore_world < <sql>，密码经环境透传）
# - DBC：同步源 DBC 到测试服 data/dbc 并重启 worldserver
#   （bash acore-deploy/scripts/acore-update-dbc.sh --local-path data/wow-dbc/src/dbc）
# - MPQ：玩家经「补丁下载」页（/api/dist/*）下载 patch-zhCN-*.mpq 放入客户端 Data/
#   （编号规则与下线见 §16.3；测试者可经 /api/dist/debug/* 下载未发布的调试构建产物）
```

## 五、`workspace/patch-jobs/` 目录结构

`workspace/patch-jobs/` 是 **按任务隔离的补丁任务与产物目录**，每个资源导出请求生成一个独立子目录。

### 5.1 定位

- 它不是最终真相源：真相源是 `data/resources/*.yaml` 和 `data/wow-dbc/src/dbc/*.dbc`。
- 它是运行时工作区：`patch export` 只写入任务元数据 `job.json`；`patch build` 按 `job.json` 中的 `resource_id` 现场读取最新 YAML，在内存中生成 DBC/SQL 计划与资源清单（不落盘快照），产物写入各自目录。
- 它**不入 Git**：属于运行时产物，可由 `job.json` 追溯历史。

### 5.2 目录内容示例

```text
workspace/patch-jobs/mount_0003/
├── job.json                   # 任务元数据、状态、产物路径（patch export 仅写此文件）
├── sql/                       # 调试构建（patch build --jobs）生成的 add/loot SQL；不入 git、不进模块
│   ├── 0003_mount_add.sql
│   └── 0003_mount_loot.sql    #   导入：patch db-apply --job mount_0003 --execute
└── plans/                     # 仅 patch build --dry-run 生成，供审查；正式 build 会清理
    ├── dbc-plan.yaml          # 现场生成的 DBC add/edit 计划
    ├── sql-plan.yaml          # 现场生成的目标表与记录
    └── assets.json            # 现场生成的模型/贴图/图标文件清单
```

调试构建的 SQL 只落这里；模块 `updates/mounts/` 里的 SQL 由 `patch build --release`
按发布阵容重生成（文件头不带日期，内容不变则字节不变），两条路径互不写入。

### 5.3 与 Agent 的关系

- Agent/Web 系统**只创建补丁任务**（仅写 `workspace/patch-jobs/{job_id}/job.json`，资源以 `data/resources/` 真相源为准）。
- `patch build` 负责按 `job.json` 现场读取资源，调用 `wow-dbc-tool` / `wow-mpq-cli` 生成最终产物。
- 应用 DBC/SQL、同步部署需要人工确认或显式参数。

### 5.4 任务状态流转

状态存储在 `job.json` 的 `status` 字段（`backend/app/schemas/patch.py` 中 `PatchJobStatus`）：

```text
requested ──patch build──▶ generated ──人工应用 SQL/MPQ──▶ applied
    │       （成功）   │
    │                 └──构建失败──▶ failed
    └──构建失败──▶ failed
```

| 状态 | 触发时机 |
|------|---------|
| `requested` | `patch export` 创建任务后。 |
| `generated` | `patch build` 成功生成该任务的 DBC/SQL 产物后。 |
| `failed` | 构建过程出错（如 DBC 冲突、资源校验失败）后。 |
| `applied` | `patch publish` 发布该任务所在批次后自动标记（重新构建会退回 `generated`）；也可手动 `patch update` / Web 任务列表。 |

## 六、DBC 与落库命令现状

### 6.1 `dbc` 组（已实现：只读查看；子模块管理仍用 git 命令）

`backend/app/cli/dbc.py` 提供 `dbc files` / `dbc query FILE` / `dbc get FILE ID` / `dbc icon-id <图标名>`（均支持 `--json`，能力定义见 §十五）。子模块管理尚无 CLI 封装：

| 用途 | 命令 |
|------|------|
| 查看子模块状态 | `git submodule status data/wow-dbc` |
| 更新子模块到远程最新 | `git submodule update --remote data/wow-dbc` |
| 查看已修改的 DBC 摘要 | `git -C data/wow-dbc status -s` |

### 6.2 落库：调试 SQL 直连导入，模块 SQL 走更新脚本（本机不可用时手工）

| 范围 | 命令 | 行为 |
|------|------|------|
| 调试任务 SQL | `patch db-apply --job mount_NNNN --execute` | 直连 `docker exec -i acore-mysql mysql` 导入 `workspace/patch-jobs/<job>/sql/*.sql`，**不登记 `updates` 账本**；默认 dry-run 只列待导入清单 |
| 调试回滚 | `patch db-apply --job mount_NNNN --revert --execute` | 只执行各文件的 DELETE 行与 lootid 回填的还原 UPDATE、按文件倒序；add 文件里 `item_template` entry < 60000（复用官方物品）时拒绝并提示需从备份恢复 |
| 模块 SQL | `patch db-apply [--id N] --execute` | 经 `acore-update-db.sh` 导入并登记 `updates`；依赖的 updates 自动加载机制与本机容器环境不匹配，**本机不可用时一律手工导入** |

手工导入（模块 SQL 的兜底；`-e MYSQL_PWD` 不带值 = 从当前环境透传，密码不进 argv 与历史）：

```bash
read -rs MYSQL_PWD && export MYSQL_PWD
docker exec -i -e MYSQL_PWD acore-mysql mysql -h127.0.0.1 -uacore_test acore_world < <sql>
unset MYSQL_PWD
```

DBC 同步到部署侧沿用 `acore-update-dbc.sh --local-path data/wow-dbc/src/dbc`。updates 目录中已导入文件的登记（`updates` 表）以导入后实际数据库状态为准，不能以文件存在与否判断是否已应用。

## 七、关键实现文件

| 文件 | 用途 |
|------|------|
| `backend/app/patches/exporter/` | 创建补丁任务目录、写 `job.json` |
| `backend/app/patches/mount_builder/` | 现场读取真相源构建 `JobContext`，调用 `wow-dbc-tool` / `wow-mpq-cli` 构建 DBC/SQL/MPQ |
| `backend/app/dbc/registry.py` | 补丁 DBC 表注册表（单一事实来源）：必发集 CreatureModelData / CreatureDisplayInfo / Spell / Item / ItemExtendedCost / MapDifficulty + 载具四表按需整套发送；自定义段修剪下界同处登记。MapDifficulty 是全局覆盖表（无自定义行、不修剪，2026-12-21 起）：patch-5 铺底带的是 40 人版 ID26，必须由合并结果覆盖，客户端才显示奥妮克希亚 10 人版与 80 级进场提示 |
| `backend/app/patches/publisher.py` | 发布 MPQ 到 `workspace/dist/{timestamp}/` |
| `backend/app/api/patches.py` | 只读 REST API：任务列表 / 详情 / 批次 / 预览 / 校验报告 / 计划 / 产物 / 审计（写操作无 HTTP 入口） |
| `backend/app/cli/patch/` | `patch export/build/publish/lineup/status/list/get/update/audit/delete/clean/db-apply` CLI（Typer 子包） |
| `backend/app/cli/dbc.py` | `dbc files/query/get/icon-id` 只读 CLI |
| `backend/app/schemas/patch.py` | `PatchJob` 等 Pydantic 模型（任务读模型；写请求模型已随 HTTP 写入口移除） |
| `backend/app/patches/dist_site.py` | 本地分发：发布批次上架 / 公告 / 下线、调试补丁下载（HTTP 入口 `api/dist.py`；外站推送链路已于「发布即上架」时移除） |
| `backend/app/audit/reports.py` | 批次校验报告（`validation-report.json`） |
| `backend/app/resources/changelog.py` | 批次变更日志生成（AI 起草 + 模板回退，dry-run 跳过） |
| `.claude/skills/build-mount-patch/SKILL.md` | Claude Skill：读取补丁任务（job.json + 真相源 YAML）生成最终 DBC/SQL/MPQ |
| `docs/arch/05DBC维护与同步方案.md` | 本方案文档 |

## 八、acore-deploy 侧适配

`acore-deploy` 不再维护 DBC 源文件，仅作为部署消费方：

- 移除 `wow-dbc/` 子模块（已执行）。
- `README.md`：说明 DBC 真相源已迁移到 `acore-resouces/data/wow-dbc`，展示推荐同步命令。
- `scripts/acore-update-dbc.sh`：帮助文本中增加 `--local-path /path/to/acore-resouces/data/wow-dbc/src/dbc` 示例。
- `.env.example`：增加 `WOW_DBC=/Users/deadwalk/Code/acore-resouces/data/wow-dbc/src/dbc` 示例。
- `docker-compose*.yml`：确保 `data/dbc/` 挂载不变。

## 九、安全约束

- Agent **不直接修改** `data/wow-dbc/src/dbc/*.dbc`，只创建 `workspace/patch-jobs/{job_id}/job.json` 补丁任务。
- DBC/SQL/MPQ 最终产物由 `patch build` 在 `output/` 中生成；子模块提交、部署同步均需人工确认。
- 子模块更新提交使用 `chore(dbc): update data/wow-dbc submodule to <short-sha>`。
- `data/sql/azerothcore-updates` 是软链接，**禁止** 强制覆盖或删除；破坏后会影响 AzerothCore 部署。

## 十、验证清单

- [x] `data/wow-dbc/src/dbc/Spell.dbc` 存在。
- [x] `patch export --type mount --id 3` 成功创建补丁任务（job.json）。
- [x] `patch build --jobs mount_0003` 成功编辑 `data/wow-dbc/src/dbc/`、生成 `data/sql/azerothcore-updates/mounts/0003_{slug}/` SQL、`workspace/mpq/{batch}/patch-mounts.mpq`。
- [x] `patch publish --start-number N` 将 MPQ 移动发布到 `workspace/dist/{timestamp}/patch-zhCN-N.mpq`（manifest/readme 随附复制，构建侧批次目录发布后清理）。
- [x] 类型检查与测试通过（`uv run mypy app/`、`uv run ruff check app/`、`uv run pytest`）。
- [x] `dbc files/query/get/icon-id` 只读命令组（§6.1 / §十五；子模块管理仍用 git 命令）。
- [x] `patch publish --batch` + `patch distro-push` 两层发布（§十六）。
- [x] `patch db-apply` 落库命令（§6.2，默认 dry-run，经 acore-update-db.sh 导入）。

## 十一、与现有 Skill 的关系

| Skill | 触发时机 | 与 patch 工作流的关系 |
|-------|---------|---------------------|
| `enrich-mount-data` / `enrich-pet-data` | 缺失 Wowhead 官方字段 | 完成后可接 `patch export` |
| `configure-mount-spell` | 需要调整 Spell.dbc 字段 | 完成后可接 `patch export` |
| `build-mount-patch` | 已有补丁任务，需要生成最终产物 | 等价于 `patch build --jobs {job_id}` |
| `export-mount-jobs` | 按筛选条件批量创建坐骑补丁任务 | 等价于多次 `patch export` |
| `publish-patch` | 本地 publish + 分发端 distro-push 两层发布（含编号警示与下线/改号） | 覆盖 `patch publish` + `patch distro-push`，见 §十六 |

## 十二、补丁产物审计记录（已实现）

> 对应需求 v1.1 §3.7（补丁任务审查记录）。目标：字段级改动审计，让用户能逐项核对生成结果与预期。实现：`app/patches/audit_report.py`（构建期写出）+ `app/audit/patch.py`（只读查询）+ `patches/mount_builder` 构建时接线。

### 12.1 数据来源（构建内存，无需重新生成）

| 数据 | 来源 | 说明 |
|------|------|------|
| DBC before 值 | `apply_dbc_operations` 中 `existing.to_dict()` 的计划字段子集（edit 前捕获） | 新增记录为 `null`；已存在未 force 重写标记 `action_taken: skipped_existing` |
| DBC after 值 | `ctx.dbc_plan` operations 的 `fields` | dry-run 与正式构建同源 |
| SQL 改动计划 | `ctx.sql_plan`（表名 + 记录 dict）+ `generate_sql` 是否落盘 | `status: written / already_exists` |
| MPQ 文件清单 | `build_mpq` 在 rmtree(staging) 前对归档文件计算 size/sha256 | 持久化为 `workspace/mpq/{batch}/manifest.json`（文件清单 + `obfuscation` 等级，当前恒为 `none`，兼作 4.3 MPQ 查看器的清单回退） |

### 12.2 产物结构

- **批次清单** `workspace/mpq/{batch}/manifest.json`：`{batch, mpq, obfuscation, generated_at, jobs, files: [{path, size_bytes, sha256, kind: dbc|asset|icon}]}`；清单本身不打入 MPQ 归档。
- **批次级审计文件** `workspace/reports/{timestamp}/audit-report.json`（与 `validation-report.json` 同目录）：
  - `jobs`：本次构建资源清单（job_id、名称、模型文件夹）
  - `dbc`：每条 operation 的 `before → after` 与 `action_taken`（added / edited / skipped_existing）
  - `sql`：每任务的 `output_sql_file`、落盘状态与目标表记录
  - `mpq`：批次路径、混淆等级、文件计数、完整清单及与上一含 manifest 批次的文件级 `diff`（added / replaced / unchanged，无前批清单时为 `null`）
- **任务级关联**：`job.json` 的 `artifacts.output` 增 `audit` 相对路径；构建结果（CLI 输出）增 `audit_path` / `manifest_path`。

### 12.3 入口无关与查阅

- 审计在 `mount_builder.build_mount_patches`（`BuildOptions` 入口）统一生成——写出逻辑在 `patches/audit_report.py`；CLI `patch build`（调试与 `--release`）与 AI Agent 调用均同源。
- 查阅：CLI `patch audit {job_id|timestamp}`（`--json` 直出报告）；HTTP `GET /api/patches/{job_id}/audit` 只读接口保留（Web 端审计视图已随导出页于 2026-12-18 移除）。查阅侧 `job.json` 一律裸读（builder 裸写 JSON，不经 Pydantic）；审计功能上线前的任务返回明确 404 提示。

### 12.4 与现有校验报告的关系

`validation-report.json`（ID 一致性 pass/fail 检查）保留不变；`audit-report.json` 回答"改了什么"，前者回答"对不对"。

## 十三、任务删除与中间产物清理（已实现）

> 对应需求 v1.1 §3.9.1 / §3.9.2。

### 13.1 任务记录删除

| 层 | 实现 |
|----|------|
| 服务 | `patches/exporter/` `delete_patch_job(job_id)`：job_id 命名模式校验（`^[a-z]+_\d{4}$`）防路径穿越；rmtree 任务目录 |
| CLI | `patch delete {job_id} [--yes]`（默认二次确认） |

HTTP 与 Web 无删除入口（2026-12-18 起 `DELETE /api/patches/{job_id}` 随 Web 导出页移除）。

边界：删除仅移除 `workspace/patch-jobs/{job_id}/`；真相源（YAML/DBC）与已生成 SQL/MPQ 产物保留；批次级审计记录不随任务删除。

### 13.2 中间产物清理

- **服务** `backend/app/patches/workspace_cleaner.py` `clean_workspace(execute, older_than_days, include_published, include_jobs, keep_latest)`：
  - 清理目标：`workspace/patch-jobs/{job_id}/`（含遗留 `plans/`，仅 `include_jobs=True`）、`workspace/mpq/{batch}/`、`workspace/reports/{batch}/`（仅 `YYYYMMDD_HHMMSS` 批次目录）、`workspace/dist-superseded/{batch}/`（超出留存数的归档批次，其报告同留存）
  - 预览与执行同形响应：`targets`（路径 + 体积 + 原因）/ `skipped`（已发布批次 / 非批次目录 / 未到期 / 受保护）/ `total_size_bytes` / `errors`（逐目录容错）
  - 守卫：只扫描四个白名单父目录，真相源与 `workspace/dist/` 永不在范围；**发布批次（manifest `mode: production`）永不清理**，`include_published=True` 也不行——它是 `patch publish` 的唯一来源；已发布批次（`patches/publisher.py` 的 `is_batch_published`）默认跳过，`include_published=True` 才包含；任务记录默认不在范围（`include_jobs=True` 才含），且**进行中（`requested`/`generated`）与发布阵容内的任务永不删除**（阵容由 `patches/lineup.py` 的 `derive_lineup()` 从 YAML 推导，`--release` 直接以这些任务目录为输入；`applied` 只代表导入过测试服，不再承担「已上线」语义），状态不可读的任务同样跳过
  - `keep_latest`（默认 1）：`workspace/mpq/` 里最新的 N 个未发布调试批次（待部署/验证）连同其报告受保护，`0` 表示不保留；发布批次不占名额，由上一条独立保护
  - 归档留存：`dist-superseded/` 只保留最近 `SUPERSEDED_RETAIN = 2` 份（`patches/publisher.py` 常量），更早的归档批次及其报告为清理目标
  - `older_than_days` 按目录 mtime 过滤，对全部目标类别（含归档）一致生效
- 入口：
  - CLI `patch clean [--execute] [--older-than N] [--include-published] [--include-jobs] [--keep-latest N]`——**默认 dry-run 预览**，`--execute` 前再次确认（对应风险应对「全部先 dry-run」）；无 HTTP 入口（2026-12-18 起 Web 导出页与写接口移除）

### 13.3 构建收尾自动修剪

每份调试批次约 700 MB，不修剪会堆满磁盘。非 dry-run 的 `patch build` 在 MPQ 打包完成后调用
`prune_build_batches(settings.patch_keep_builds, current_batch)`（`workspace_cleaner.py`）：

- 只保留最新 N 个未发布**调试**批次（含本次刚构建的批次，N 缺省 `patch_keep_builds = 3`，`config.py`），更旧的未发布调试批次及其报告直接删除（**不经过 dry-run 确认**）。
- 与 `clean_workspace` 共用同一套判定：发布批次（production）、已发布批次、非批次目录、归档与 dist 永不触碰；发布批次不占 keep_latest 名额；删除失败只记警告，不影响已完成的构建。
- 不检查构建状态（此时状态仍为 `running`），也不会删本次批次；`patch_keep_builds <= 0` 关闭自动修剪。

## 十四、规划：MPQ 加密与混淆（不改子模块路线）🚧

> 对应需求 v1.1 §3.8。前提：不修改 `wow-mpq-cli` 子模块，仅用 `mpqcli create` 现有参数。

### 14.1 混淆等级

| 等级 | 参数 | 效果 |
|------|------|------|
| `none`（现状） | — | 常规 MPQ，任意工具可完整解包 |
| `basic`（基础混淆，推荐默认） | `--file-flags1 0 --file-flags2 0`（省略内部 `(listfile)`/`(attributes)` 文件） | 常见 MPQ 工具无法列出文件名，需逐个猜路径才能提取 |
| `encrypted`（实验性） | `basic` + `--flags 0x00010000`（MPQ_FILE_ENCRYPTED） | 文件内容按 MPQ 标准加密存储 |

可选附加：`-s` 弱数字签名（防篡改校验，非保密）。

### 14.2 已知限制（须如实告知用户）

- StormLib 的 MPQ 文件加密密钥由**文件名派生**、客户端可自动解密——该加密**不构成真正的保密**，只提高提取门槛。
- 内部路径**不可改名**：客户端按 `DBFilesClient\*.dbc` 等标准路径加载，混淆空间仅在"是否可枚举"层面。
- `encrypted` 级别下客户端能否正常读取加密的 `DBFilesClient` **需测试服实测**，存在不兼容风险；`basic` 级不改变文件内容，客户端无感。
- 强混淆（自定义密钥、彻底改名映射）需 fork `wow-mpq-cli` 子模块——记录为备选升级路线，本轮不采用。

### 14.3 集成点

**配置面**：

- CLI：`patch build [--release] [--obfuscation none|basic]`——缺省按构建身份取值：**`--release` 为 `basic`（正式补丁默认混淆）**，调试构建 `none`（本地要抽查清单）。`BuildOptions.resolved_obfuscation()` 按同一规则解析，非法等级直接报错。构建无 HTTP 入口（2026-12-18 起）。
- publish 守卫（`patches/publisher.py`）：manifest `obfuscation != basic` 的 production 批次拒绝发布（2026-12-18 首个 `--release` 批次因 CLI 无混淆参数而未混淆），确需发未混淆包必须显式 `--allow-unobfuscated`。
- `build_mpq`（`patches/mount_builder/`）按该参数在 `mpqcli create` 追加对应参数（见 14.1 等级表）。

**产物标记**：

- 构建时写入 `workspace/mpq/{batch}/manifest.json`：文件清单 + `obfuscation` 字段——同一产物兼作审计对照与 MPQ 查看器清单回退（见 [04 §9.4](04模型与贴图渲染架构.md)）。
- `publish` 到 `workspace/dist/` 时沿用批次混淆标记，避免把 `encrypted` 产物误判为损坏。
- Web 任务列表以徽章显示混淆等级。

**与查看器联动**：`basic` 混淆档案的枚举依赖 manifest / 外部 listfile；`encrypted` 不影响系统侧枚举（StormLib 按文件名派生密钥自动解密）。见 04 §9.4。

**上线顺序与验证**：

1. 先启用 `basic`（文件内容不变、客户端无感，无验证依赖）。
2. `encrypted` 需测试服实测通过后才开放，checklist：① `DBFilesClient` 的 DBC 正常加载 → ② `Interface` 图标 BLP 正常显示 → ③ creature 模型/贴图正常渲染 → ④ 骑乘后进入世界无崩溃；逐项记录环境与结果。
3. 回滚：`patch build --release --obfuscation none` 重建，发布时需 `patch publish --allow-unobfuscated`（默认拦截未混淆批次）。

## 十五、DBC 数据查看器（只读）（已实现，Phase 4.4）

> 对应需求 v1.3 §3.10。目标：在系统内**只读**查看 / 搜索 `data/wow-dbc/src/dbc/` 的 DBC 记录，便于数据排查与对照。查看器不提供任何写入口——数据修改统一经资源编辑 + `patch build`（YAML 真相源单向数据流）。
>
> **实现落点**：`app/dbc/reader.py`（20B header 轻读 + DBCFile LRU mtime 缓存 + 单字段过滤分页）、`app/dbc/annotation.py`（registry mtime 缓存的来源映射）、`api/dbc.py` 三个通用端点与既有 ItemDisplayInfo 端点并存、CLI `dbc files/query/get`、Web `/dbc` 三栏页（`pages/DbcPage.tsx` + `features/dbc/`）。记录标识：schema 含 `ID` 字段用其值，否则回退 1-based 行号。增量：记录 Diff 对比（对比模式指定 A/B 两条记录 → 宽弹窗字段级对比，仅差异/全部过滤 + 字段搜索，可复制为纯文本供外部 AI 分析；纯前端计算，复用 records/{id} 端点）。

### 15.1 能力与数据源

| 能力 | 可行性 | 现状依据 |
|------|--------|---------|
| 查看 / 搜索 | ✅ 能力现成 | `wow_dbc_tool` 的 `DBCFile.query` 支持按字段过滤（`ID__gt`、`Name__contains` 等后缀语法，`dbc_file.py:86, 18-26`）；`schemas/` 目录 245 个 JSON schema 与 245 个 DBC 一一对应（`schema/registry.py:95-113`）；后端已有 mtime 进程缓存模式可泛化（`app/dbc/query.py:28-62`） |

规模约束：`data/wow-dbc/src/dbc/` 共 **245 个文件约 93MB**（Spell.dbc 最大）→ 记录读取必须分页 + mtime 缓存，禁止全量载入响应。

现有差距：`api/dbc.py` 仅硬编码 ItemDisplayInfo 两个 GET 端点（`api/dbc.py:13-35`）；前端无通用 DBC 表格组件。

### 15.2 来源资源标注

只读查看器的核心增值：服务层从 `data/registry.json` + 各资源 YAML 的 `dbc.*` 子结构派生来源映射（`{(dbc_file, record_id) → [来源资源]}`，按 mtime 缓存），记录表格对命中记录标注来源资源徽章，点击跳转资源详情：

| 类别 | YAML 字段 → DBC 文件 |
|------|---------------------|
| 补丁写入（patch build 维护） | `dbc.creature_model_data.id` → CreatureModelData.dbc、`dbc.creature_display_info.id` → CreatureDisplayInfo.dbc、`dbc.spell.id` → Spell.dbc、`dbc.item.id` → Item.dbc |
| 官方引用（资源指向官方记录） | `dbc.item.display_id` → ItemDisplayInfo.dbc、`dbc.spell.icon_id` → SpellIcon.dbc、`dbc.spell.visual_id` → SpellVisual*.dbc |

（pets / npcs 取各自 YAML 子集；字段结构以 `schemas/dbc.py:45-107` 与实际 YAML 为准。两类记录在查看器中仅作标注区分，均不可编辑。）

### 15.3 API / CLI / Web 设计

**API**（扩展 `api/dbc.py`，已实现；仅只读 GET；分页遵循系统约定 `page/page_size` + `{total, page, page_size, items}`，参照 `resources.py:216-233`）：

| 端点 | 说明 |
|------|------|
| `GET /api/dbc/files` | DBC 文件清单（记录数、大小、schema 注册状态） |
| `GET /api/dbc/{file}/records` | 记录分页列表（`page/page_size` + 字段过滤，字段名来自 schema） |
| `GET /api/dbc/{file}/records/{id}` | 单记录详情（含来源资源标注） |

**服务模块布局**：通用读取落 `app/dbc/reader.py`（文件列表 20B header 轻读；记录读取 `DBCFile` LRU 缓存，键 `(mtime_ns, size)`）；来源资源标注落 `app/dbc/annotation.py`（registry.json mtime 缓存）；`api/dbc.py` 仅做薄路由。过滤参数显式三段 `?field=&op=&value=`（op ∈ eq/contains/gt/lt），字段不在 schema 或值类型不匹配返回 400。

**CLI**：`backend/app/cli/dbc.py` 提供 `dbc files` / `dbc query FILE` / `dbc get FILE ID`（均支持 `--json`；§6.1 子模块管理命令另行规划）。

**Web**：新路由 `/dbc` + 只读页面（文件列表侧栏 + `DbcTableViewer` 记录表格 + 来源资源徽章）；`DbcTableViewer` 为新组件，与 04 §九 MPQ 查看器共用。

### 15.4 与其他规划的关系

- **§6.1 `dbc` 命令组**：子模块管理（status/pull/diff）与数据查看（query/get）同组不同子命令。
- **04 §九 MPQ 查看器**：通用 DBC 读取能力统一由本节定义（api/dbc.py）；MPQ 内提取出的 `.dbc` 复用同一 API 形态与 `DbcTableViewer`。
- **§十二 审计记录**：查看器不产生写操作；DBC 变化仍全部来自 `patch build`，其审计由 §十二 覆盖。

### 15.5 已知限制（须如实提示）

- 仅支持标准 20 字节 WDBC 格式（`header.py:15-24`）；WDB2 等扩展格式不支持（现有 245 个文件均在能力范围内）。
- 4 字节对齐假设：`record_size ≠ field_count × 4` 的文件信任原 header 解析（`header.py:66` 注释），字段展示以 schema 为准。
- 字符串存储编码为 latin-1 系，界面显示非 ASCII 字符时需按实际编码处理，异常字节显示转义而非报错。

## 十六、补丁维护体系：两类补丁、转正与基线（已实现）

> 2026-12-01 重构：分发站能力并入本系统，`workspace/dist/` 即玩家下载真相源
> （发布落盘即上架，无需推送动作）；旧「本地 publish → 分发端 distro-push」
> 两层模型连同外站推送链路（`patch_distro_client`）已于 2026-11-23 移除。补丁分两类：

### 16.1 两类补丁与维护位置

| 类别 | 位置 | 文件名 | 可见性 | 下载方式 |
|------|------|--------|--------|---------|
| **调试补丁**（构建产物） | `workspace/mpq/{批次}/` | `patch-mounts.mpq` | 玩家不可见 | `GET /api/dist/debug/batches` + `GET /api/dist/debug/download/{batch}?filename=patch-zhCN-N.mpq`（dist 权限：admin + viewer；`filename` 可选保存名，仅接受客户端会加载的 `patch-zhCN-[1-9].mpq` 槽位名） |
| **正式补丁**（已发布） | `workspace/dist/{批次}/` | `patch-zhCN-{N}.mpq` | 玩家可见（发布即上架） | `GET /api/dist/tree` + `GET /api/dist/download/{batch}/patch-zhCN-N.mpq`（dist 权限） |

- **发布**：`patch publish [--batch {batch}]`——**只接受 `mode: production` 的批次**
  （唯一来源是 `patch build --release`，见 [06](06坐骑调试与发布分层方案.md)）。
  调试批次（`mode: staging`）与无 mode 的历史批次显式 `--batch` 选中即拒绝（提示用
  `--release` 重建），未指定时忽略；未指定的发布批次多于一个时必须 `--batch`（防止
  把历史发布批次一并上架）；一个都没有时报错并列出被跳过的调试批次。「转正」
  （调试批次直接上架）已废止。流程：发布前行保全校验（`check_client_preservation`，
  见 §16.2，在批次 manifest `retired_auto` 的自动退役作用域内执行）→ dist 里编号 ≥
  目标编号的旧批次自动归档到 `workspace/dist-superseded/{batch}/`（同卷改名，回滚点
  不删；归档目录已有同名批次则中止，需手工处理）→ MPQ 移动改名（不重复占磁盘），
  manifest/readme/changelog 随附复制，dist 侧 manifest 回写发布信息（patch_number/
  patch_file/size/sha256/md5），批次内任务标记 `applied` 并更新产物登记路径，构建侧
  目录清理。`--dry-run` 只打印「将归档 / 将发布」清单，不动任何文件。响应 `next_number`
  为本次占用的槽位（槽位复用，下次发布仍用它）。
- **下线**：`DELETE /api/dist/batches/{batch}`（admin）——删除 dist 批次目录，
  玩家立即不可见。同号重发不再需要先下线：publish 会自动归档旧批次。
- **回滚**：`dist-superseded/` 里的上一版批次可手工移回 `dist/` 恢复上架
  （玩家公告等元数据随批次目录保留）。
- **玩家公告**：批次目录 `changelog.md` 是真相源，`PATCH /api/dist/batches/{batch}` 改写。

### 16.2 自存档案链（客户端卷加载已移除）

DBC 合并（补丁表必须是客户端生效表的超集，否则整表覆盖语义会让客户端丢行）
与发布前行保全校验需要一个始终可用的基线。2026-12-01 起**不再扫描客户端卷**
（`/Volumes/魔兽世界` 不挂载也能构建、发布），档案链全部自存：

| 位置 | 内容 | 角色 |
|------|------|------|
| `workspace/patch5-baseline/patch-zhCN-5.mpq` | 1 年前自制 MCC 全量内容包（29441 文件：发行方图标库、历史坐骑资产、18 张 DBC），路径形态 DBC | **发行方档案**（槽位 5）——DBC 合并的发行方基线；每次发版整包铺进 staging 打底，产物以同名 `patch-zhCN-5.mpq` 发布覆盖它（单补丁自足，不丢内容） |
| `data/wow-dbc/` 子模块 | 我们维护的行（源基线） | 补丁内容的出发点 |
| `workspace/baseline/` | `baseline.mpq` + `baseline.json`（patch_file/patch_number） | **正式补丁基线**：publish 成功时滚动快照；dist 批次被下线删除后仍存活 |
| `workspace/dist/` 现存批次 | 已上架正式补丁 | 快照缺失时兜底（如老版本升级上来还没跑过新 publish） |

消费方（发行方链走 `client_state.archives()`，正式补丁链走
`client_state.published_archives()`，并存时行集取并集）：

- **构建**（`dbc_merge.resolve_merge_copies`）：合并源 = patch-5 发行方基线 +
  正式补丁基线（殿后补并集）。打包侧 `_baseline.stage_patch5_baseline` 先把
  patch-5 整包 extract 进 staging 底层，管线产物（合并 DBC、图标、资产闭包）
  按同路径覆盖其上。
- **发布守卫**（`check_client_preservation`）：新补丁不得比档案链上任何副本
  少行；patch-5 基线与正式补丁基线双缺才拒绝（此时可显式
  `--allow-missing-client-state` 放行）。
- **混淆档案**（`basic` 起，正式补丁基线全是混淆包）：`(listfile)` 被剥除后
  `mpqcli list` 只剩占位名，按清单找不到表——但按路径哈希 `read`/`extract`
  仍然有效（[04 §9.2](04模型与贴图渲染架构.md)）。`client_state.baseline_table_copies`
  在清单落空时按 `DBFilesClient\<表名>` 显式探测（只吞「文件不存在」，其余读取
  错误照抛）；表缓存键含档案 mtime/大小（同槽位重发后档案同名，不串档）；同标签
  的旧变体缓存（listing 与表目录）在该标签每次进程内首次被读取时自动清除，只保留
  档案链上现存副本（`client_state` 快照 + dist 批次）各自的变体，缓存不随发版次数
  累积；
  发布守卫对混淆包必须显式传表名清单（`_shipped_tables` 取自批次 manifest 的
  `files[].path`），未传则报错而非放行。
  > 2026-12-13 丢行事故：切混淆后的第一个包正常（当时链上基线还是上一版未混淆包），
  > 第二个包起合并与守卫同时失明——已剔除坐骑 #139 四件套等 8 行静默丢失，
  > 无任何报错。**守卫失明不报错**，重建后仍须人工比对新旧包 DBC 行集。
- 构建产物 `manifest.json` 的 `patch5_baseline` 段（sha256/文件数）与
  `client_state` 段（发行方档案 + 正式补丁基线）记录本次构建依据，供审计。
- **退役行名单**（`data/dbc-retired.yaml`，2026-12-17 起）：行保全只补不删，已发布过的
  坐骑退场后其四件套行会经档案链（快照 + dist）永远并回下一次构建。名单按表列出
  **我们发布过、现已退场**的行 ID，是删除这些行的唯一合法通道：
  1. `merge_table` 不再从任何档案副本并回名单内的 ID（manifest `client_state.tables[].retired_skipped`
     记录本次跳过的行）；
  2. 行保全守卫（`verify_row_preservation` / `verify_mpq_preserves_client_rows`）对名单内 ID 豁免；
  3. 源表 `data/wow-dbc` 仍含名单内行时合并直接报错——源行必须同步删除
     （`DBCFile.delete(ID=)` 就地保存，K 编号随之作废、不得复用）；
  4. **发行方行禁止入名单**（加入前逐个确认该 ID 不在 patch-5 发行方基线里——枚举残留时
     每张表都要减去 publisher ID，否则等于主动删玩家客户端的既有内容）。patch-5 是一年前
     的全量内容包，混有早期历史坐骑的 Spell/CDI/CMD 行（0012/0020/0023、0028–0043、
     0146–0453 等），这些行随铺底保留、不退役；早期 failed 坐骑只退役我们独有发布的行
     （如 0012/0020/0023 的 Item 行）。
  退场操作序：测试库删四件套（服务端召唤闸门）→ 源表删行 → 名单加 ID → 同一次构建出包。
  现役名单 35 行：0110/0466（2026-12-16 删列表）与 0111/0201/0364/0397/0429/0454
  （2026-12-17 调试不通过退场）的四件套 32 行 + 0012/0020/0023 的 Item 行 3 条。
- **自动退役**（2026-12-18 起，`--release` 构建，`_prune.py`）：发布构建按阵容修剪源表——
  待删 = 非阵容 YAML 声明的 ID − 阵容 YAML 声明的 ID − 官方段（`PRUNE_MIN_IDS` 以下）
  − **发行方基线行**（patch-5 里有的只报告、不删、不入作用域，同「发行方行禁止入名单」）。
  阵容外坐骑声明的**全部**自定义 ID（本次删掉的 + 源表本就没有的）按表写入批次 manifest
  `retired_auto`；构建合并与 publish 行保全守卫都以 `dbc_merge.RetiredRows.load(auto=retired_auto)`
  显式传入本次调用的退役集合（名单文件 ∪ 自动退役），对这些 ID 豁免——不设进程级状态，
  其它调用方（如默认只读名单文件的合并）互不可见。含「源表本就没有」的行是必要的：它们可能还在档案链（上一版
  发布包 / 快照）里，发布前重跑 `--release` 时若不进作用域会被并回新包。该集合由阵容
  派生、每次发布重算，不必手写进 `dbc-retired.yaml`；名单仍适用于「不在任何非阵容 YAML
  声明里」的退场行（如已删 YAML 的 0110/0466）。首次运行（批次 `20261218_010425`）
  自动退役 #0385 四件套（CMD 104381 / CDI 140381 / Spell 80381 / Item 204091；
  #0385 pending/testing 自然退出阵容）。
  > 修剪与名单都看不见「没有 YAML 声明的行」：2026-12-18 清点源表有 43 行自定义 ID 行
  > 不归属任何 YAML（CDI 7 / Spell 9 / Item 27），其中 42 行是 patch-5 发行方基线里的
  > 早期历史坐骑行（行保全必须保留、发行方行禁入名单）；Item 90008 只存在于正式补丁基线，
  > 它是盲盒「冰封远征补给包」的手写渠道物品行（MCC `2026_12_01_01_mcc_wlk_blind_box_90008.sql`，
  > 渠道与掉率以飞书「WLK 掉落总表」为准），**必须保留、禁止入名单**——入名单会让
  > 补丁删掉玩家客户端的这个物品。

> 历史注记：卷加载时代链上曾含客户端卷里的 patch-5 数字形态档案
> （整档案重命名 `File%08d.dbc`），为此实现过按 ID 双向重合的数字形态识别；
> 卷加载移除后链上只有路径形态档案，识别逻辑（`table_identity` 等）一并删除。

### 16.3 编号规则（3.3.5 客户端硬上限 9；正式补丁统一 5 号）

- **2026-12-29 改定：所有正式补丁统一为 `patch-zhCN-5.mpq`，同名覆盖玩家手动安装的旧 5 号；
  `publish --start-number` 对 6–9 硬拒绝。** 玩家会自行安装反和谐等高编号补丁，我们每多占
  一个编号，玩家就得调整自己的补丁序号；而玩家早就熟悉 5 号这一个槽位（旧 5 号是 1 年前
  自制的 MCC 全量包，玩家手动安装、启动器不管），所以正式补丁只占 5 号。发版 = 全量重建
  所有阵容任务（旧 5 号整包铺底 + DBC 行合并，产物 ⊇ 旧 5，见 §16.2），publish 时 dist 里
  编号 ≥ 5 的旧批次（含切换前发的 6 号批次）自动归档到 `dist-superseded/`，新批次占用 5 号。
- **为什么 6 号是陷阱**：客户端按编号大覆盖小，一旦发过 6 号，之后的 5 号更新在玩家机器上
  永远不生效，且残留高号包极难让玩家清理干净（「重下补丁仍崩」即此因）。切换前的 6 号
  从未对玩家发布（玩家手里没有），测试机上的 6 号须手工删除。
- 编号不再自动续接：`--start-number` 缺省 5，直接作为本次发布编号（响应
  `next_number` 与之相同）；超出 1–9（Wow.exe 12340 硬编码加载名单，10 号起
  **静默不加载**——2026-11-24 雷龙事故、2026-11-25 载具座位事故两次实锤）或高于 5
  均直接拒绝。
- 1–4 号是官方发行方的槽位，我们从不占用；`client_state` 里我们的 5 号（角色组 OURS）
  压过发行方基线的 5 号（PUBLISHER），但它的独有行仍须经 DBC 合并并入。
- 发版后须公告玩家：把 `patch-zhCN-5.mpq` 放进 `Data/zhCN/` **同名直接覆盖**旧 5 号；
  **删除客户端 `Data/zhCN/` 下任何 `patch-zhCN-6/7/8/9.mpq`**（会压住 5 号）；
  官方发行方的 `patch-zhCN.MPQ`…`patch-zhCN-4.MPQ` **必须保留**（批次 `changelog.md`
  已含此说明）。
- 安全值查询：`GET /api/dist/batches`（admin）现有批次的 `patch_number`。

### 16.4 分发端外推（可选，旧两层模型）

`patch distro-push --batch {batch}` 仍可把 dist 批次推送到外部分发站
（不可逆、对玩家可见；下线/改号见 `PATCH/DELETE /api/patches/distro/*`）。
当前主链路不经过它——系统内 dist 即终态。

## 十七、Quest.dbc 能力（立项，未实施）

> **状态**：2026-12-22 立项（物品方案的 P2，见 [09 §七](09物品资源管理方案.md)）。实施前先过 §17.0 必要性实测门；门不过则只做归档（§17.1），不做发行。

### 17.0 必要性实测门（先做）

3.3.5 客户端的任务信息主通道是服务端 `SMSG_QUEST_QUERY_RESPONSE`（落 `Cache/WDB/zhCN/questcache.wdb`），标题 / 目标 / 奖励 / 日常标记都来自服务端；Quest.dbc 在客户端的读取面没有权威清单，**它对自定义任务与奖励槽的客户端表现是否有影响未经实测**。实施前在测试客户端做对照：同一任务（建议 13245，`RewardItem2=90008`）在「客户端 Quest.dbc 无该行 / 有该行」两种状态下比较任务日志奖励展示、任务面板与地图 POI、日常标记与重置、UI 报错，每种状态都先清 `Cache/WDB` 再测。全部无差异 → 降级为「只归档不发行」（§17.1 仍做，§17.2–17.4 不做）。

### 17.1 归档与 schema

- 现状：`data/wow-dbc/src/dbc/` 245 张表里**没有 Quest.dbc**，`tools/wow-dbc-tool/schemas/` 也没有 `Quest.schema.json`（只有 QuestFactionReward / QuestInfo / QuestSort / QuestXP）。两件都要补。
- schema：按 [WoWDBDefs](https://github.com/wowdev/WoWDBDefs) `Quest.dbd` 的 3.3.5 分支整理 `Quest.schema.json`（字段顺序 / 类型 / 字符串列），与现有 schema 文件的 `source` 同源。**必须用已知客户端文件校验**：取 `workspace/patch5-baseline/patch-zhCN-5.mpq` 与高清端根目录包里的 `DBFilesClient\Quest.dbc`，按 schema 解析后核对「20 字节头 + record_count × record_size + string_block_size == 文件大小」（`dbc/reader.py` 的头轻读口径）；对不上即 schema 错，不得带病入库。
- 归档：以**高清端根目录包**的 Quest.dbc 为源（含发行方 / HD 自定义行，原因见 §17.3），经 `wow-dbc-tool` 规范化重建后入子模块（同 Item.dbc，字符串块规范化便于字节级比较）。
- 注册：`dbc/registry.py` 新增 `QUEST = DbcTableSpec("Quest.dbc", prune_min_id=None)`。任务 ID 是官方连续段、自定义任务没有独立 ID 段 → **永不修剪**（与 ItemExtendedCost 同类：共享表只改行不删行）；`required_in_patch` 由 §17.0 结论决定——发行时必须为 `True`（否则整表覆盖语义会丢行，§16.2）。

### 17.2 写入路径（物品 YAML → Quest.dbc 行）

- 真相源仍是物品资源的 `acquisition.quest_reward`（[09 §三](09物品资源管理方案.md)）：它改**服务端** `quest_template` 的奖励槽；Quest.dbc 行是同一声明的**客户端镜像**（奖励槽 / 数量 / 可选奖励等列，具体列名以 §17.1 schema 为准）。
- Quest.dbc 行**不是**资源 YAML 独立声明的整行：任务行有上百字段且属官方 / 模块数据，YAML 只持有奖励槽真相。写法 = 「以档案现有行为底 + 覆盖 YAML 声明的奖励槽」，与 MapDifficulty ID26 的整行覆盖不同。
- 实现点：`exporter/dbc_plan.py` 增 `_build_quest_plan(item)`，对每条 `quest_reward`（含 `detach`）生成 `DbcPlanOperation(action="update", record_id=quest_id, fields=奖励槽列)`；`mount_builder/_dbc.py` 的 update 语义 = 读现有行、覆盖字段、按 ID 升序回写（ID 乱序 = 客户端二分查找失败的崩溃雷区，同 Item.dbc）；档案里没有该任务行 → 构建报 error 并列出任务 ID（不静默新增官方不存在的任务）。

### 17.3 合并、行保全与基线

- 进入 `DBC_TABLES` 后自动纳入现有机制：`dbc_merge.resolve_merge_copies`（发行方 patch-5 基线 + 正式补丁基线并集）、`check_client_preservation` 发布守卫（新包不得比档案链少行）、`baseline.mpq` 滚动快照、混淆包按 manifest `files[].path` 显式传表名（§16.2）。
- **整表覆盖风险**：高清端根目录包若自带 Quest.dbc 自定义行，而合并源只有 patch-5 + 正式补丁基线，第一次发版就会把它们抹掉（2026-12-20 ItemDisplayInfo 等五表核对过的同类风险）。首次纳入发行前必须枚举**高清端根目录包 + patch-5 + 正式补丁基线**三源的 Quest.dbc 行集，并集全部进入合并源后才能打开 `required_in_patch`。
- `data/dbc-retired.yaml` 对 Quest.dbc 不适用（永不修剪，无退役语义）。

### 17.4 首次发行顺序

1. §17.0 实测有差异 → §17.1 schema 校验 + 归档 → Linux 容器跑 pytest（大小写 / 路径匹配）。
2. §17.3 三源行集核对 → 合并源完整 → 首个含 Quest.dbc 的 `patch build --release` → 发布守卫通过 → **人工比对新旧包 Quest.dbc 行集**（守卫失明不报错，§16.2）。
3. 发版后公告玩家清 `Cache/WDB`（questcache 与 DBC 不一致时客户端可能沿用旧缓存）。

### 17.5 不在范围

`LFGRewards.dbc` / `LFGDungeons.dbc` 的随机英雄首通奖励（24788 不挂接，[09 §九](09物品资源管理方案.md) 裁定 3）；任务标题 / 正文本地化（客户端文本走 questcache，不走 DBC）。

## 十八、相关文档

| 文档 | 路径 |
|------|------|
| Agent 交互架构 | `docs/arch/03Agent交互架构.md` |
| 数据存储设计 | `docs/arch/02数据存储设计.md` |
| 整体架构设计 | `docs/arch/01整体架构设计.md` |
| 物品资源管理方案 | `docs/arch/09物品资源管理方案.md` |
