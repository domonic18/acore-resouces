---
name: publish-patch
description: >
  将已构建的坐骑 MPQ 补丁发布上架到 workspace/dist/（发布即上架，玩家「补丁下载」页
  立即生效，无独立分发站）。遵循单槽位 patch-zhCN-6.mpq 策略（先归档旧 dist 至
  workspace/dist-superseded/，再显式传 --batch 与 --start-number 6 覆盖发布，严禁
  新增 7/8/9 号），包含行保全校验、失败回滚与线上批次管理入口。
argument-hint: --batch <批次> [--dry-run] [--allow-missing-client-state]
allowed-tools: [Read, Bash]
model: sonnet
---

# /publish-patch

发布已构建的坐骑补丁 MPQ。**发布即上架**：`patch publish` 把 MPQ 从 `workspace/mpq/<批次>/` 移动改名到 `workspace/dist/<批次>/patch-zhCN-6.mpq`，并回写 `manifest.json`（含编号/大小/SHA256/MD5）与滚动 `workspace/baseline/` 基线快照；玩家在资源系统「补丁下载」页（`/dist`）立即看到最新批次，已无旧版 `patch distro-push` 独立分发站。

> 若需要「重建 + 发布 + 同步测试服 DBC/SQL + 推 Windows 客户端」一站式闭环，改用 `/deploy-mount-test`。

## ⚠️ 补丁编号硬规则（2026-12-13 定案，先读这里）

1. **所有补丁统一单槽位 `patch-zhCN-6.mpq`，严禁新增 `7/8/9` 号**：
   - `patch-zhCN-6.mpq` 由 `workspace/patch5-baseline/patch-zhCN-5.mpq` 整包打底、单补丁自足；
   - 3.3.5a 客户端硬上限为 `9`（`patch-zhCN-10` 起静默不加载），且 MPQ 按编号大覆盖小，测试期随手产生的 `patch-zhCN-7/8/9.mpq` 会在客户端残留并静默压过后续所有 6 号包。
2. **复用 6 号槽位必须先归档旧 `workspace/dist/<旧批次>`**：
   - `patch_publisher.py` 计算起点为 `max(--start-number, dist 现有最大号 + 1)`；若旧批次还留在 `workspace/dist/`，新批次会被自动编成 `7` 号。
   - 发布前把旧批次移入 `workspace/dist-superseded/`，再带 `--start-number 6` 发布。
3. **永远显式传 `--batch <批次时间戳>`**：
   - 不传 `--batch` 会把 `workspace/mpq/` 下所有历史调试目录全扫进 `6/7/8/9` 号。
4. **必须全量构建后再发布**：
   - MPQ 的 DBC 是整表覆盖，`patch publish` 内置 `check_client_preservation` 行保全校验——若新包少了客户端基线行（`workspace/patch5-baseline/` + `workspace/baseline/`）会直接拦截发布。

## 输入格式

- `--batch <时间戳>`：**必传**，指定要发布的批次目录名（位于 `workspace/mpq/<批次>/`）。
- `--dry-run`：仅预览目标编号与路径，不移动文件、不改状态。
- `--allow-missing-client-state`：仅在无任何基线时放行校验（正常环境不要传）。

## 执行流程

### 0. 前置检查

1. 确认本次改动的坐骑已过 `/verify-model`（至少层 A 静态审计无 error、改模型时过层 D 崩溃红线）。
2. 确认待发布批次存在且是全量构建（对照现役 `workspace/dist/*/manifest.json` 的任务数）：
   ```bash
   ls -la workspace/mpq/ workspace/dist/
   ```
3. **向用户确认发布**（发布即上架，玩家下载页立即可见）。

### 1. 预览目标路径（推荐）

```bash
uv run --project backend python -m app.cli patch publish --batch <新批次> --start-number 6 --dry-run
```

### 2. 归档旧 dist 并单槽位发布 `patch-zhCN-6.mpq`

```bash
OLD_BATCH=$(basename "$(dirname workspace/dist/*/manifest.json)")
mkdir -p workspace/dist-superseded
mv "workspace/dist/$OLD_BATCH" "workspace/dist-superseded/$OLD_BATCH"

uv run --project backend python -m app.cli patch publish --batch <新批次> --start-number 6
```

成功效果：
- `workspace/mpq/<新批次>/patch-mounts.mpq` 移动改名为 `workspace/dist/<新批次>/patch-zhCN-6.mpq`（同时复制 `manifest.json`/`readme.txt`/`listfile.txt`/`changelog.md`）；
- 回写 `manifest.json` 的 `patch_number`/`patch_file`/`patch_size_bytes`/`patch_sha256`/`patch_md5`；
- 自动滚动更新 `workspace/baseline/baseline.mpq` + `baseline.json`；
- 清理构建侧 `workspace/mpq/<新批次>/`，并将参与的补丁任务状态标为 `applied`。

**若 `publish` 报错（如行保全校验拦截），立即回滚旧 dist 避免玩家下载页空白**：
```bash
mv "workspace/dist-superseded/$OLD_BATCH" "workspace/dist/$OLD_BATCH"
```

### 3. 核对上架状态

```bash
ls -lh workspace/dist/<新批次>/
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print({k:d.get(k) for k in ("batch","patch_number","patch_file","patch_size_bytes","patch_sha256","patch_md5")}); print("jobs:", len(d.get("jobs",[])))' \
  workspace/dist/<新批次>/manifest.json
```

并提醒玩家/测试：**下载最新 `patch-zhCN-6.mpq` 覆盖原文件，并删除客户端 `Data/zhCN/` 下任何残留的 `patch-zhCN-7/8/9.mpq`**（保留官方 `patch-zhCN.MPQ`~`-4`；`-5` 可留可删）。

## 线上批次管理接口（admin 鉴权）

| 需求 | 入口 |
|------|------|
| 查看玩家下载树 | `GET /api/dist/tree` |
| 查看全部批次与孤立目录 | `GET /api/dist/batches` |
| 修改批次公告/元数据（不动 MPQ） | `PATCH /api/dist/batches/{batch}` |
| 下线批次（删 dist 下批次目录） | `DELETE /api/dist/batches/{batch}` |

## 失败处理

- **无批次可发布**：`workspace/mpq/ 中没有可发布的批次` → 先用 `/build-mount-patch` 或 `/deploy-mount-test` 构建。
- **编号变成 7 或报错超 9**：`workspace/dist/` 下未先移走旧批次，或漏传 `--batch` 扫入历史构建目录。
- **行保全校验阻止发布**：立即把旧批次从 `workspace/dist-superseded/` 移回 `workspace/dist/`，检查构建任务清单是否遗漏现役坐骑，或 `data/wow-dbc` 是否有缺失行。
- **发布中途失败**：dist 侧缺少 `patch-zhCN-*.mpq`（`is_batch_published` 判未发布），修复原因后重跑即可自愈。

## 示例

```
/publish-patch --batch 20261213_022119 --dry-run
/publish-patch --batch 20261213_022119
```
