# acore-resouces Backend - Claude Code AI 上下文文件

> 本目录下的规则是对项目根目录 [CLAUDE.md](../CLAUDE.md) 通用规则的补充。请先阅读根目录的通用规则。

## 1. 技术栈

- **Python**: 3.11+
- **包管理**: `uv`（统一使用，不是 python/python3/pip）
- **Web 框架**: FastAPI 0.110+ / Uvicorn
- **ORM**: SQLAlchemy 2.0+
- **数据验证**: Pydantic 2.5+ / Pydantic Settings
- **CLI**: Typer 0.12+
- **测试**: pytest
- **运行时数据**: SQLite（位于 `workspace/data/`）

## 2. Python 编码规范

### 类型提示（必需）

- **始终**为函数参数和返回值使用类型提示。
- 优先使用 `T | None` 语法（Python 3.11+）；容器类型用内建泛型
  （`list[str]`、`dict[str, int]`），只有 `Any`/`Callable` 等才从 `typing` 导入。
- 对数据结构使用 Pydantic 模型。

```python
# 良好示例
def get_mount_by_id(
    mount_id: int,
    include_dbc: bool = True
) -> Mount | None:
    """根据 ID 获取坐骑资源。"""
    pass
```

### 命名约定

| 类型 | 规范 | 示例 |
|------|------|------|
| 类 | PascalCase | `ResourceStore`, `MountSchema` |
| 函数/方法 | snake_case | `load_resource`, `sync_to_sqlite` |
| 常量 | UPPER_SNAKE_CASE | `DEFAULT_PAGE_SIZE` |
| 私有方法 | 前导下划线 | `_validate_input` |
| Pydantic 模型 | PascalCase（缩写词首字母大写；请求 `*Request`、路由顶层响应 `*Out`） | `DbcPlan`、`LoginOut` |
| 数据库模型 | PascalCase | `Mount`, `Pet`, `Npc`, `Costume`, `Item` |
| API 端点 | snake_case | `get_mount` |

### 文档要求

- 每个模块需要文档字符串。
- 每个公共函数需要文档字符串。
- 使用 Google 风格的文档字符串。

```python
def resolve_texture_files(
    model_folder: str,
    texture_variations: list[str | None]
) -> list[Path]:
    """根据模型文件夹和贴图变体名称解析本地 .blp 文件路径。

    Args:
        model_folder: 资源模型目录名。
        texture_variations: 贴图变体名称列表。

    Returns:
        匹配到的 .blp 文件路径列表。
    """
    pass
```

## 3. 架构规范

### 薄路由、重服务的分层架构

- 路由层只处理 HTTP 逻辑（参数验证、响应格式、状态码、异常转换）。
- 业务逻辑在服务层实现。
- 正确使用 HTTP 状态码。
- 使用一致的 JSON 响应格式。
- 列表端点支持分页。

### 后端包布局

- `core/`：横切基础 —— `config.py`、`json_io.py`、`errors.py`（`AppError` 基类）、`paths.py`（工作区/发布区路径、回收站 `trash_dir()` 与批次命名单一来源）、`path_display.py`。
- `dbc/`（叶子）：`registry.py`（DBC 表注册表）、`reader.py`、`query.py`、`record_filter.py`（记录查询单字段过滤）、`annotation.py`、`constants.py`（`CUSTOM_ITEM_MIN_ENTRY`、`DBC_ARCHIVE_DIR`，`Item.dbc` 自定义段下界唯一真相源）。
- `preview/`：`.m2`/`.blp` 解析与模型/贴图预览（含 `texture_variations.py` 贴图替换槽映射）；不依赖任何业务域。
- `resources/`：`store.py`（YAML 主存储）、`repository.py`（SQLite 查询缓存）、`update.py`、`validation.py`、`relationships.py`（通用关系校验规则引擎）、`costume_validation.py`（变装 ID 段 / 物品口径 / 形态校验，`docs/arch/08`）、`item_validation.py`（物品跨表一致性与渠道 / 内容物规则，`docs/arch/09`）、`item_adoption.py` / `item_adoption_sql.py`（物品建档：DBC 对照、组装与紧凑 YAML / 测试库 SQL 查询与 TSV 解析）、`source_refs.py`（资源 YAML → `sources/` 路径引用索引）、`source_file_errors.py` / `source_file_rules.py` / `source_files.py`（资源目录条目删除 / 重命名：领域异常、目标类型规则与 YAML 改写计划、服务与回收站，`docs/arch/02` §7.3）、`importer.py`、`import_check.py`、`changelog.py`、`asset_closure.py`。
- `patches/`：补丁域 —— `store.py`（任务/批次索引）、`errors.py`（领域异常）、`context.py`（`JobContext` 与 job 发现）、`constants.py`（`SqlTable` 表名与 DELETE 定位列、正式补丁槽位编号）、`plans.py`、`artifacts.py`、`batches.py`、`lineup.py`、`publisher.py` + `superseded.py` / `preservation.py` / `publish_baseline.py`（旧批次归档 / 行保全校验 / 基线快照收尾）、`dist_site.py`、`workspace_cleaner.py`、`sql_parsing.py`（INSERT 解析、SQL 字面量与 lootid 回填 / 还原语句，`mount_builder` 与 `db_applier` 共用）、`build_log.py`、`audit_report.py`、`icon_infra.py`、`mpq_obfuscator.py`；子包 `exporter/`（`templates.py` 字段模板、`dbc_plan.py` / `vehicle_plan.py` / `sql_plan.py` 计划生成、`jobs.py` job CRUD、`assets.py` / `zero_ref.py` 资产快照与除零扫描）、`mount_builder/`（坐骑补丁构建，包内 `_*.py` 只经 `__init__` 门面；SQL 生成 `_sql.py`、DELETE 定位 `_sql_delete.py`）、`mpq_inspector/`（`archives.py` / `listing.py` / `extract.py`）、`db_applier/`（`--job` 直连导入 / `--revert` 只跑 DELETE 与 lootid 还原）、`dbc_merge/`、`client_state/`。
- `audit/`：审计域（只读组合资源与补丁状态）—— 坐骑静态审计 `mount.py` + `issues.py` / `mount_dbc.py` / `mount_textures.py` / `mount_assets.py`、`mount_view.py`、`mount_flow.py`、`patch.py`（审计报告读取）、`compare.py`、`reports.py`（校验报告读取）。
- `auth/`：`service.py`（账号与令牌）、`sso.py`（lokta 主站 SSO 协议）、`groups.py`（用户组与分组绑定）、`permissions.py`（权限码与生效权限）、`errors.py`、`throttle.py`（登录限流）、`security.py`（JWT 中间件）。
- `ai/`：`service.py`（LLM 配置）。
- `wowhead/`：单层包（`__init__.py` 门面导出 `search_*`；`browser.py` / `urls.py` / `extractors.py` / `mount.py` / `pet.py` / `npc.py` / `config.py` / `errors.py` / `jobs.py`）；`wago/`：`client.py`、`models.py`。
- `api/`：薄路由（路由函数名不带 `_endpoint` 后缀）；`get_db` / `get_current_user` / `require_admin` 一律经 `api/deps.py` 再导出，路由禁止直接 import `app.db`。所有 JSON 路由必须声明 `response_model`（响应模型在 `app/schemas/` 按域分文件，命名见 `docs/arch/07` §五），禁止返回 `dict[str, Any]`。
- `cli/`：Typer 命令（`patch/` 为子包：`lifecycle.py` export/build/publish、`release.py` lineup/status/db-apply、`jobs.py`、`workspace.py`；`openapi.py` 导出契约）；`db/`、`models/`、`schemas/`：会话、ORM、Pydantic 模型（按域分文件，`schemas/` 同时承载全部路由的 `response_model` 响应契约）。
- 分层依赖单向（`api > audit > patches > resources > 领域叶子 > 基础`），由 `uv run lint-imports` 守卫，全貌见根目录 `docs/arch/07` §1.2。

### 数据存储分层

- **YAML/JSON 文件**（`data/resources/`）：资源定义主存储，纳入 Git。
- **SQLite**（`workspace/data/acore_resource.db`）：运行时查询缓存，不入 Git。
- **原始资源**（`sources/`）：`.m2`/`.blp`/`.png`/`.gif`，不入 Git。
- **运行时缓存**（`workspace/assets/`）：缩略图，不入 Git。
- **运行时日志**（`workspace/logs/`）：应用日志，不入 Git。

### 状态管理

- YAML 文件是资源定义的唯一真相来源。
- SQLite 在启动/变更时从 YAML 同步，仅用于运行时查询和筛选。
- `registry.json` 由系统同步生成，Agent 不直接修改。

## 4. 开发工具链

**统一使用 `uv`（不是 python/python3/pip）**：

```bash
# 安装/同步依赖
uv sync

# 运行 FastAPI 服务
uv run uvicorn app.main:app --reload --port 8000

# 运行 CLI
uv run python -m app.cli resource list --type mount

# 导出 OpenAPI 契约（响应模型变更后必跑并提交 backend/openapi.json，CI 检查漂移）
uv run python -m app.cli openapi export --out openapi.json

# 运行测试
uv run pytest
uv run pytest -xvs tests/unit/test_validators.py

# 类型检查
uv run mypy app/

# 代码质量（与 CI 同口径）
uv run ruff check app tests
uv run ruff format --check app tests
uv run ruff check --fix app tests
uv run ruff format app tests

# 添加依赖
uv add <package>

# 添加开发依赖
uv add --group dev <package>
```

## 5. 测试规范

测试框架 pytest，用例位于 `backend/tests/`（`unit/` + `integration/`）：
`uv run pytest`，单个用例 `uv run pytest -xvs tests/unit/test_validators.py`。

- **共享工厂** `tests/factories.py`（纯函数）：资源 `make_mount` / `make_pet` / `make_npc` /
  `make_costume` /
  `make_item` /
  `write_resource`，任务 `write_job` / `write_resource_job` / `make_job_context`，批次
  `make_batch_dir`，二进制夹具 `make_wdbc` / `make_m2_bytes` / `write_m2` / `make_skin_bytes` /
  `write_skin` / `make_anim_record`。**禁止在测试文件里重复定义同类 helper**：机制相同直接调
  工厂，只补本场景参数的写薄封装并委托工厂，机制确实不同的才自建（见 `docs/arch/07` §六）。
- **工作区隔离**：`tests/conftest.py` 的 `workspace_dirs`（补丁工作区）与 `resource_workspace`
  （再隔离 YAML 真相源、registry 与 SQLite 缓存）把 `settings` 指到 `tmp_path`；需要落 YAML 的
  用例一律用 `resource_workspace`，不要碰仓库 `data/`。
- **覆盖率棘轮**：`pyproject.toml` `[tool.coverage.report] fail_under = 74`（按 CI 实测校准），只升不降（下调需
  用户裁定）；新模块必须带测试。

## 6. 鉴权与分发（SSO + 用户组 + 委托验证 + 玩家下载）

- **账号来源**：lokta 主站账号经跨站 SSO 打通（`local_user.portal_user_id` 唯一索引
  绑定主站用户 ID，首次登录自动建 viewer 号、无本地密码、未分组即无权限）；同时
  保留本地管理员账号（bcrypt，`POST /api/auth/login` 仅 admin 角色允许本地密码
  登录，作应急后门）。**普通账号的本地密码登录与委托验证已停用**：`POST
  /api/auth/verify`（`X-Delegation-Key` 恒时比较）只对 admin 账号通过；创建账号
  仅能建本地管理员，主站账号由 SSO 回调建号（用户名冲突加 `_p{主站ID}` 后缀）。
  SSO 账号禁重置密码/自改密码，提示指向主站改密。
- **首次启动**：`local_user` 表为空且配置了 `AUTH_BOOTSTRAP_ADMIN_PASSWORD` 时，
  自动创建 `admin` 账号；表空且未配置时登录接口返回明确的配置错误提示。
- **`.env` 必填项**：`AUTH_JWT_SECRET`（≥32 字节随机）；可选项
  `AUTH_BOOTSTRAP_ADMIN_PASSWORD`（仅首启建 admin）、`AUTH_DELEGATION_KEY`
  （为空时 verify 端点整体禁用）、SSO 四项 `AUTH_SSO_PORTAL_URL`（主站公开源）、
  `AUTH_SSO_SHARED_SECRET`（与主站一致的断言签名密钥）、`AUTH_SSO_REDIRECT_URI`
  （本系统回调地址 `/api/auth/sso/callback`）、`AUTH_SSO_FRONTEND_URL`（成功跳转
  的前端源，缺省由 redirect_uri 派生）；前三项齐全 SSO 才启用（`/api/auth/sso/status`
  返回 enabled），缺省=登录页只显示本地管理员表单。缺失必填项时接口明确报错，
  绝不硬编码兜底。
- **角色规则**：两级角色 admin/viewer 存在 `local_user.role`，viewer 即玩家；
  管理员可在「账号权限」页建本地管理员、改角色、重置密码、删除（不可操作自己），
  并管理用户组与账号分组。
- **用户组与查看权限**：查看权限是用户组预设（`user_group` 表，`local_user.group_id`
  外键绑定，一账号一组）：权限码 `PERMISSION_CODES = ("dist", "mount", "pet",
  "npc", "costume", "item")` 存 `user_group.permissions`（JSON 数组）。admin 隐式全量；viewer 取所属
  用户组预设，**未分组即无任何查看权限**（→ 前端 `/no-access`）。有成员的用户组
  禁止删除。**权限实时生效**：JWT 的 `perms` claim 仅作登录时快照，中间件每请求
  `load_account_state` 按库内当前用户组解析生效权限，改组成员或改组权限无需重新
  登录；改角色则吊销令牌。中间件按前缀路由：`/api/auth*` 恒通、`/api/dist*` 需
  dist、`/api/resources/{mount|pet|npc|costume|item}*` 需对应权限（list/detail/relationships/
  flow/assets 全覆盖）、`/api/preview*` 任一资源权限即可（图标/缩略图跨类型共用，
  松散门控——决策已确认）；其余路径（dbc/mpq/patches/settings/system/wowhead/
  files）仅 admin。写权限不依赖此组模型：非 GET 仅 admin 规则照旧。
  存量库缺 `group_id`/`portal_user_id`/`token_version` 列时 `_ensure_local_table()`
  自动 ALTER 并补建 `uq_local_user_portal_user_id` 唯一索引；旧 `permissions` 列
  废弃不再读取（存量 viewer 未分组即无权限，由管理员补绑用户组）。
- **SSO 协议**（`app/auth/sso.py` + `api/auth_sso.py`）：
  `GET /api/auth/sso/status`（enabled）、`GET /api/auth/sso/login?next=`（校验
  next 仅站内相对路径，生成 state JWT（含 nonce/next/iat/exp）+ HttpOnly Cookie
  `acore_sso_state`（SameSite=Lax，Path=/api/auth/sso，600s），302 到
  `{主站}/sso/authorize?redirect_uri=&state=`）、`GET /api/auth/sso/callback?code=&state=`
  （验 state 签名与 Cookie nonce 恒时比对 → 验主站断言 HS256 共享密钥：
  `iss=acore-portal`、`aud=acore-resources`、`sub`=主站用户 ID、`token_use=sso`、
  必验 exp → 按 `portal_user_id` 找/建本地 viewer → 签发本系统 JWT，302 前端
  `{FRONTEND_URL}/sso/callback#token=<JWT>&next=<encoded>`；失败 302
  `/login?local=1&sso_error=<code>`，未配置 503）。前端回调页落 token 后跳 next。
- **端点**（`api/auth.py` + `api/auth_groups.py`）：`/login`、`/verify` 为公开端点
  （verify 路由内自校验委托密钥）；`/api/auth/sso/*` 三个端点均为公开端点
  （浏览器导航无 Bearer 头，安全性由 state 与短时断言保证）。`/accounts` 系列、
  `/groups`（GET/POST、PUT/DELETE `/groups/{group_id}`）与
  `PUT /accounts/{account_id}/group`（`group_id=null` 解绑）仅 admin；
  `PUT /api/auth/me/password` 仅需登录（在 `WRITE_EXEMPTS` 豁免，bootstrap
  admin 的首次改密入口；主站账号拒绝）。
- **中间件**（`app/auth/security.py`）：只拦 `/api/*`；放行 `OPTIONS`、公开端点；
  token 取 `Authorization: Bearer` 头，缺失时兜底 `?token=` 查询参数
  （浏览器 `<a href>`/`<img src>` 下载带不了 Header；权衡：token 会进访问日志，
  仅对 `QUERY_TOKEN_PREFIXES` 前缀生效：preview / dist 下载 / 调试补丁下载 /
  files artifact，其余路径带 `?token=` 不认）；viewer 走 `_viewer_permitted` 前缀权限路由（见「查看权限」），
  未命中一律 403「权限不足：当前账号无权访问该内容」；GET 仅需登录；非 GET 默认 admin
  （豁免清单 `WRITE_EXEMPTS`：wowhead 搜索、AI 连通性测试、改自己密码）。
  **必须在 CORS 之前 `add_middleware`**，让 CORS 保持最外层（Starlette 后加者在最外层）。
- **令牌与登录防护**：JWT 载荷含 `exp`（`auth_jwt_expire_hours`，缺省 8h）/`iat`/
  `ver`（账号 `token_version`），中间件校验签名与过期，并按 `sub` 每请求回查账号
  （`load_account_state`）：账号已删、角色或 `token_version` 变化即 401——登出、
  改密、改角色递增 `token_version`，对已签发令牌立即生效（旧库无该列时
  `_ensure_local_table()` 自动 ALTER，缺省 0 与无 `ver` 旧令牌一致）；改组内
  成员/user 组权限不吊销令牌，权限每请求实时解析。登录限流
  `app/auth/throttle.py` 按用户名（casefold）计 10 次失败 / 300s 窗口，超限
  抛 `LoginThrottledError` → 429 + `Retry-After`；用户名不存在时用 `_DUMMY_HASH`
  做一次等价 bcrypt 校验，不泄露「账号是否存在」的时序信号。
- **补丁分发**（`patches/dist_site.py` + `api/dist.py`）：发布即上架——`publish`
  把 MPQ 移入 `workspace/dist/{批次}/` 并写 manifest 补丁编号（正式补丁统一
  `patch-zhCN-5.mpq`、同名覆盖玩家手动安装的旧 5 号（产物以旧 5 全量包整包打底），
  `--start-number` 对 6–9 硬拒绝（高号会压住 5 号且与玩家自装补丁冲突）；`publish` 只接受 `patch build --release` 产出的
  `mode: production` 批次，调试批次与无 mode 的历史批次一律拒绝；未发布的发布批次
  多于一个必须 `--batch` 指定；dist 里
  同号/高号旧批次自动归档到 `workspace/dist-superseded/`，`patch clean` 只保留最近
  2 份），`GET /api/dist/tree`
  即列出该批次；下载走 `GET /api/dist/download/{path}`（resolve 后限 dist 目录、
  仅 `.mpq`、`FileResponse` 附件下载）。管理操作（批次列表/改公告/下线）要求 admin。
  调试补丁（构建产物 `workspace/mpq/{批次}/patch-mounts.mpq`）经
  `GET /api/dist/debug/batches` + `/api/dist/debug/download/{batch}?filename=`
  下载（dist 权限，`filename` 仅接受 `patch-zhCN-[1-9].mpq` 槽位名）；
  构建收尾自动修剪：`patch build` 完成后只保留最新 `patch_keep_builds`（缺省 3）
  个未发布批次，更旧的直接删（`workspace_cleaner.prune_build_batches`）；
  `patch clean` 默认不含任务记录、保留最新 1 个未发布批次；任务记录只保留
  `requested`、阵容（`patch lineup`，= 调试通过且 testing/official）内、以及所在
  调试批次本次仍被保留的 `generated` job（`generated` 是构建终态，不单独算在调），
  其余可删，发布批次（production）永不清理；
  档案链自存不依赖客户端卷（卷加载已移除）：发行方基线 =
  `workspace/patch5-baseline/patch-zhCN-5.mpq`（打包整包铺底 + DBC 合并基线），
  正式补丁基线 = `workspace/baseline/` publish 滚动快照 + dist 现存批次，
  `client_state` 的 listing/表缓存按标签自动淘汰旧变体（不随发版累积），
  全链路见 `docs/arch/05DBC维护与同步方案.md` §16.2。
- **调试/发布分层**（`patches/mount_builder`，`docs/arch/06`）：YAML 状态是唯一的门——
  调试构建（`patch build`）只产出 staging 批次，SQL 只落
  `workspace/patch-jobs/<job>/sql/`，经 `patch db-apply --job mount_NNNN --execute`
  （变装任务 id 为 `costume_NNNN`，同链）
  直连测试库（`--revert` 回滚）；发布区（模块 `mounts/` SQL、wow-dbc 工作区、阵容）
  只由 `patch build --release` 重建为阵容的纯函数（先 `--dry-run --json` 看计划；
  现役补丁含非阵容 job 时预检中止，确认后 `--accept-lineup-shrink`），非阵容自定义
  DBC 行被修剪并以批次 manifest `retired_auto` 自动退役（含发行方基线行保护）。
  `--release` 缺省 `basic` 混淆（正式补丁默认混淆，`--obfuscation none|basic` 覆盖；
  调试构建缺省 `none`），`publish` 拒绝 manifest `obfuscation != basic` 的批次
  （`--allow-unobfuscated` 显式放行，HTTP 不暴露）。`patch export` 在 CLI 层
  （`cli/patch/lifecycle.py`）先跑与 `GET /api/patches/preview` 同源的
  `build_patch_preview`：error 级问题拒绝创建任务（退出码 4，`--json` 带 `issues`，
  `--force` 放行），warning 只提示；门放在 CLI 而非 `create_patch_job`，因为分层
  禁止 `patches` 依赖 `audit`，且 `_release.py` 按阵容建任务不走此门。
- **测试**：`tests/conftest.py` 的 autouse fixture 会剥离 AuthMiddleware，
  中间件行为由 `tests/unit/test_auth_middleware.py` 单独用最小 app 覆盖。

## 7. 任务完成后检查清单

完成后端编码任务后：

1. **类型安全**：`uv run mypy app/`
2. **测试**：`uv run pytest`
3. **代码质量**：`uv run ruff check --fix app tests` + `uv run ruff format app tests`
4. **文件大小棘轮**：仓库根 `python scripts/check_file_sizes.py`（见 `docs/arch/07` §三）
5. **验证**：API 端点的输入验证和错误处理
6. **文档**：确保代码注释和文档字符串保持最新
