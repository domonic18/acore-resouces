---
name: wowmodding-lookup
description: >
  wowmodding.net（model-changing.net 继任站）模型资源搜索与下载。当用户要求搜索/
  下载 wowmodding 上的模型资源（坐骑包、生物模型、3.3.5 回迁包）、查看资源详情、
  或为自定义坐骑寻找新模型素材时使用。凭据走 ~/.config/wowmodding/credentials.json，
  严禁把凭据写进仓库任何文件。
argument-hint: search <关键词> | file <id> | download <id> [输出目录] | login | whoami
allowed-tools: [Read, Write, Bash, Grep, Glob]
model: haiku
---

# wowmodding-lookup

wowmodding.net 搜索与下载（已实测封装为脚本，不要手写抓取逻辑）。

## 前置：凭据配置

- 配置文件 `~/.config/wowmodding/credentials.json`（chmod 600，**在仓库外**）：
  `{"email": "...", "password": "...", "user_agent": "可选"}`
- 缺失时创建模板并提醒用户填入；**严禁**把 email/password 写进仓库、日志或本文件。
- 搜索/详情游客可用，**下载必须登录**。Discord OAuth 是弹窗流程无法脚本化，登录失败时提示用户人工登录验证账号，再回来排查。

## 命令

```bash
SCRIPT=.claude/skills/wowmodding-lookup/scripts/wowmodding.py
python3 $SCRIPT search "mount pack"        # 站内搜索，输出: file-id + 标题（已过滤非文件结果）
python3 $SCRIPT search "mount" --page 2    # 翻页（搜索默认只返回第一页）
python3 $SCRIPT file 310                   # 详情: 标题/作者/大小/日期/下载量/下载链接
python3 $SCRIPT download 310               # 下载到 sources/wowmodding/（自动登录）
python3 $SCRIPT download 310 -o /tmp/x     # 指定输出目录
python3 $SCRIPT login                      # 仅建立会话（cookies 存 ~/.config/wowmodding/session.cookies）
python3 $SCRIPT whoami                     # 查会话状态
```

只按 ID 访问也行：`/files/file/<id>-x/` 会 301 到规范 slug（脚本已处理）。

## 站点事实（2026-12-02 实测）

- IPS 4 论坛；登录表单 POST `/login/`（auth/password/csrfKey/remember_me/_processLogin=usernamepassword，脚本封装）
- 下载链接在文件页内，形如 `?do=download&csrfKey=...`，csrf 每会话刷新，先取页面再下载
- curl 直连可用、反爬轻；UA 必须像浏览器；偶发 TLS 握手抖动，重试即可；请求间已内置 0.4s 间隔，勿并发抓取
- Downloads 区 379 个文件（Models 110 / Client Patches 75 / Tools 95）；核心作者 **Atraxian**（profile 12181）专做 3.3.5 坐骑回迁包，龙系/DF 坐骑包口碑好，包内自带 DBC 添加说明与推荐 scale

## 下载后归位（与 resources 系统对接，2026-12-02 定案）

1. **暂存**：`download` 产物默认落 `sources/wowmodding/`（不入 git 的中转区）。
2. **解压归位**：按资源类型放系统模型目录——
   ```bash
   unzip -o sources/wowmodding/<包>.zip -d /tmp/<名>_extract
   mkdir -p "sources/mounts/<外层文件夹名>/<内层模型文件夹>/"
   cp /tmp/<名>_extract/<包内目录>/* "sources/mounts/<外层文件夹名>/<内层模型文件夹>/"
   rm -rf /tmp/<名>_extract
   ```
   命名约定（照现有库：`sources/mounts/Camel骑乘骆驼/Camel/`）：
   - 外层文件夹 = `{EnglishName}{中文名}`（如 `MurlocMount鱼人坐骑`），将来与 YAML `model_folder` 完全一致
   - 内层模型文件夹 = 模型英文名，**保留磁盘大小写**；zip 内所有文件平铺放进去
   - 扩展名统一小写（含大写的用 `mv -f` 改名，macOS 大小写不敏感）
   - `.skin`/`.phys` 等扩展不在 resolver 识别范围（`asset_resolver.py` ASSET_EXTENSIONS 只认 .m2/.blp/.png/.gif/.anim），但原样保留不影响
3. **登记草稿（2026-12-02 起用 `resource import` 命令）**：归位后系统仍不感知——必须登记 YAML 才有 verify/preview/patch 三条管线入口。用内置命令生成登记草稿（自动预检 + id 分配 max+1 + 预检报告/贴图变体候选写进 notes）：
   ```bash
   cd backend && uv run python -m app.cli resource import "sources/mounts/MurlocMount鱼人坐骑" mount --yes
   # 外部目录/zip 必须加 --folder 指定外层文件夹名；目录内多 M2 用 --model-name 消歧；--id 手动指定
   ```
   草稿只填 id / model_folder / dbc.creature_model_data.model_name / notes，状态 pending / not_added；预检 error（M2 解析失败、缺 .skin、缺外部 .anim）会阻断登记，warning 只记录不阻断。manual 模板手抄路径仍可用，但 import 能提前暴露坏包。
4. **登记是人工关卡**：`resource import` 只生成草稿（pending / not_added，不进补丁），正式补全 official_db / 星级 / DBC·DB 四件套并上线由用户裁量；跑 import 前先跟用户确认要不要登记（未登记模型是用户主动裁量的，禁止擅自登记上线）。
5. **登记后必跑 `/verify-model`**——社区转换品带病（挂点块损坏、贴图表清零、骨名缺失、动画组头改写、外部 .anim 越界）是普遍现象，import 预检只是入门级门槛，不能替代完整验证。
6. 转换工具（MultiConverter/M2Mod/WDBX Editor）也在该站 Tools 区可下，用本 skill 搜索 `converter` 等关键词。

## 失败处理

- **登录返回「display name, email address or password was incorrect」**（2026-12-02 实测）：当前配置的 Discord 账号在 wowmodding 没有站内密码（OAuth 注册的账号默认无密码）。两条修复路，让用户任选：
  1. **推荐**：在 wowmodding 站内给账号设站内密码（Account Settings → Password，或「Forgot password」走邮箱重置），把新密码更新进 credentials.json，之后自动登录生效；
  2. 人工浏览器登录（Discord OAuth）后导出 cookies（Netscape/cookies.txt 格式，浏览器扩展 Get cookies.txt）存为 `~/.config/wowmodding/session.cookies`，脚本会直接加载（whoami 显示「已登录」即可下载）。
- **游客下载返回 403**（2026-12-02 实测）：下载必须登录态，无游客下载通道。
- HTTP 429/超时：等待后重试单次，不要循环轰炸
- csrfKey 找不到/页面结构变化：说明站点改版，回主会话重新探测登录页结构，更新脚本
