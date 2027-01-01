---
name: publish-patch
description: >
  将已构建的坐骑 MPQ 补丁发布上架到 workspace/dist/（发布即上架，玩家「补丁下载」页
  立即生效，无独立分发站）。遵循单槽位 patch-zhCN-5.mpq 策略（publish 自动把 dist 旧
  批次归档到 workspace/dist-superseded/，显式传 --batch 覆盖发布，--start-number 对
  6–9 硬拒绝），包含行保全校验、失败回滚与线上批次管理入口。
argument-hint: --batch <批次> [--dry-run] [--allow-missing-client-state]
allowed-tools: [Read, Bash]
model: sonnet
---

# /publish-patch

发布已构建的坐骑补丁 MPQ。**发布即上架**：`patch publish` 把 MPQ 从 `workspace/mpq/<批次>/` 移动改名到 `workspace/dist/<批次>/patch-zhCN-5.mpq`，并回写 `manifest.json`（含编号/大小/SHA256/MD5）与滚动 `workspace/baseline/` 基线快照；玩家在资源系统「补丁下载」页（`/dist`）立即看到最新批次，已无旧版 `patch distro-push` 独立分发站。

> 若需要「重建 + 发布 + 同步测试服 DBC/SQL + 推 Windows 客户端」一站式闭环，改用 `/deploy-mount-test`。

## ⚠️ 补丁编号硬规则（2026-12-29 改定，先读这里）

1. **所有正式补丁统一 5 号槽位 `patch-zhCN-5.mpq`，同名覆盖玩家手动安装的旧 5 号；`--start-number` 对 6–9 硬拒绝**：
   - 产物由 `workspace/patch5-baseline/patch-zhCN-5.mpq`（1 年前自制的 MCC 全量包，玩家手动安装、启动器不管）整包打底 + DBC 行合并，单补丁自足；
   - 玩家会自装反和谐等高编号补丁，我们每多占一个编号玩家就得调整自己的补丁序号——正式补丁只占 5 号这一个槽位；
   - MPQ 按编号大覆盖小：一旦发过 6 号，之后的 5 号更新在玩家机器上永远不生效，且与玩家自装的高号补丁冲突。切换前的 6 号从未对玩家发布（玩家手里没有）；
   - 3.3.5a 客户端硬上限为 `9`（`patch-zhCN-10` 起静默不加载）；后端拒收 `--start-number` 超出 1–9 或高于 5（ValueError）。
2. **复用 5 号槽位：旧 dist 批次由 publish 自动归档，不要再手工 `mv`**：
   - 发布前 `patches/publisher.py` 的 `archive_superseded` 把 `workspace/dist/` 里编号 ≥ 目标编号的批次移入 `workspace/dist-superseded/<批次>/`（同卷改名，回滚点不删）；`--dry-run` 会打印「将归档旧批次」清单。
   - 归档目录已有同名批次时发布中止（「归档目录已存在同名批次」），需手工处理后再发。
   - `dist-superseded/` 只保留最近 2 份（`patch clean` 清更早的），回滚用 `mv workspace/dist-superseded/<旧批次> workspace/dist/`。
3. **永远显式传 `--batch <批次时间戳>`**：
   - 未发布批次多于一个而后端未收到 `--batch` 时直接拒绝并列出候选（「待发布批次多于一个」）；只有恰好一个未发布批次时可省略。
   - 调试过程中的历史构建批次用 `patch clean` 清理，不要靠发布扫入。
4. **必须全量构建后再发布**：
   - MPQ 的 DBC 是整表覆盖，`patch publish` 内置 `check_client_preservation` 行保全校验——若新包少了客户端基线行（`workspace/patch5-baseline/` + `workspace/baseline/`）会直接拦截发布。校验在归档之前执行，校验失败不会移动任何 dist 批次。

## 输入格式

- `--batch <时间戳>`：待发布批次目录名（位于 `workspace/mpq/<批次>/`）；未发布批次多于一个时必传。
- `--dry-run`：仅预览将归档的旧批次与目标编号/路径，不移动文件、不改状态。
- `--allow-missing-client-state`：仅在无任何基线时放行校验（正常环境不要传）。

## 执行流程

### 0. 前置检查

1. 确认本次改动的坐骑已过 `/verify-model`（至少层 A 静态审计无 error、改模型时过层 D 崩溃红线）。
2. 确认待发布批次存在且是全量构建（对照现役 `workspace/dist/*/manifest.json` 的任务数）：
   ```bash
   ls -la workspace/mpq/ workspace/dist/ workspace/dist-superseded/
   ```
3. **向用户确认发布**（发布即上架，玩家下载页立即可见；dist 现有批次会被归档）。

### 1. 预览归档与目标路径（推荐）

```bash
uv run --project backend python -m app.cli patch publish --batch <新批次> --dry-run
```

输出应含「[干跑] 将归档旧批次： <旧批次> -> dist-superseded/」与「[干跑] 将发布： <新批次> -> ...patch-zhCN-5.mpq」（首次发 5 号时会把切换前的 6 号现役批次归档，属预期）。

### 2. 单槽位发布 `patch-zhCN-5.mpq`（自动归档旧批次）

```bash
uv run --project backend python -m app.cli patch publish --batch <新批次>
```

成功效果：
- 先打印「已归档旧批次： <旧批次>」（dist 同号/高号批次移入 `workspace/dist-superseded/`）；
- `workspace/mpq/<新批次>/patch-mounts.mpq` 移动改名为 `workspace/dist/<新批次>/patch-zhCN-5.mpq`（同时复制 `manifest.json`/`readme.txt`/`listfile.txt`/`changelog.md`）；
- 回写 `manifest.json` 的 `patch_number`/`patch_file`/`patch_size_bytes`/`patch_sha256`/`patch_md5`；
- 自动滚动更新 `workspace/baseline/baseline.mpq` + `baseline.json`；
- 清理构建侧 `workspace/mpq/<新批次>/`，并将参与的补丁任务状态标为 `applied`。

**若 `publish` 报错**：
- 行保全校验拦截（输出未出现「已归档旧批次」）：dist 未被动过，无需回滚，修构建后重发。
- 归档之后的步骤失败（已打印「已归档旧批次」，dist 缺 `patch-zhCN-*.mpq`）：立即回滚旧 dist 避免玩家下载页空白，修复原因后重跑即可自愈：
  ```bash
  mv "workspace/dist-superseded/$OLD_BATCH" "workspace/dist/$OLD_BATCH"
  ```

### 3. 核对上架状态

```bash
ls -lh workspace/dist/<新批次>/
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print({k:d.get(k) for k in ("batch","patch_number","patch_file","patch_size_bytes","patch_sha256","patch_md5")}); print("jobs:", len(d.get("jobs",[])))' \
  workspace/dist/<新批次>/manifest.json
```

并提醒玩家/测试：**把最新 `patch-zhCN-5.mpq` 放进 `Data/zhCN/` 同名直接覆盖旧 5 号，并删除客户端 `Data/zhCN/` 下任何 `patch-zhCN-6/7/8/9.mpq`**（会压住 5 号）；**官方 `patch-zhCN.MPQ`~`-4` 必须保留**（游戏原有自定义物品的行在里面，删了丢图标）。

## 线上批次管理接口（admin 鉴权）

| 需求 | 入口 |
|------|------|
| 查看玩家下载树 | `GET /api/dist/tree` |
| 查看全部批次与孤立目录 | `GET /api/dist/batches` |
| 修改批次公告/元数据（不动 MPQ） | `PATCH /api/dist/batches/{batch}` |
| 下线批次（删 dist 下批次目录） | `DELETE /api/dist/batches/{batch}` |

## 失败处理

- **无批次可发布**：`workspace/mpq/ 中没有可发布的批次` → 先用 `/build-mount-patch` 或 `/deploy-mount-test` 构建。
- **待发布批次多于一个**：加 `--batch <批次>` 指定；历史调试批次用 `patch clean`（默认保留最新 1 个未发布批次）清掉。
- **归档目录已存在同名批次**：`dist-superseded/` 有残留同名目录，确认后删除或改名再发。
- **行保全校验阻止发布**：检查构建任务清单是否遗漏现役坐骑，或 `data/wow-dbc` 是否有缺失自定义行；dist 未被动过。
- **发布中途失败**（归档后）：见步骤 2 的回滚命令；dist 侧缺少 `patch-zhCN-*.mpq`（`is_batch_published` 判未发布），修复原因后重跑即可自愈。

## 示例

```
/publish-patch --batch 20261213_022119 --dry-run
/publish-patch --batch 20261213_022119
```
