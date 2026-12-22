# acore-resouces Frontend - Claude Code AI 上下文文件

> 本目录的规则是对项目根 [CLAUDE.md](../../CLAUDE.md) 通用规则的补充。请先阅读根目录的通用规则。

## 1. 技术栈

- **框架**: React 18.3+
- **语言**: TypeScript 5.3+
- **构建工具**: Vite 5.0+
- **样式**: Tailwind CSS 3.4+ + 项目自建语义 CSS 类
- **状态管理**: TanStack Query 5+
- **3D 渲染**: Three.js 0.160+ / @react-three/fiber / @react-three/drei
- **HTTP 客户端**: 原生 fetch（`src/shared/api.ts`）+ TanStack Query
- **图标**: lucide-react
- **测试**: Vitest 2（仅纯函数层，node 环境）

> **没有引入 shadcn/ui**。依赖里只有 `@radix-ui/react-tooltip`（仅用于 TooltipProvider）。
> 通用组件原语在 `src/shared/components/ui/`（`Dialog` / `Badge`），
> 其余组件用 `src/index.css` + `src/prototype.css` 里的语义类。

## 2. 项目结构

```
apps/web/src/
├── app/                  # 路由壳（router / AppLayout / Sidebar / 鉴权守卫）
├── features/
│   ├── resources/        # 资源业务（列表 / 详情 / 只读生产流程卡）
│   │   ├── components/   # 含 form/ badges/ resource-detail/ 等本域组件
│   │   ├── hooks/
│   │   └── lib/          # 业务常量与纯函数（camelCase 文件名）
│   ├── dbc/              # DBC 查看器
│   ├── mpq/              # MPQ 查看器
│   ├── dist/             # 分发页（含 lib/constants.ts、styles/ 样式分片，入口 dist-wow.css 只做 @import）
│   ├── files/            # 资源目录树与预览（hooks/ 树视图状态、删除 / 重命名；lib/ 纯函数）
│   ├── accounts/         # 账号管理（页面逻辑与组件）
│   ├── auth/             # 登录态（横切层，hooks/useAuth、AuthContext）
│   ├── dashboard/        # 首页统计卡片
│   └── settings/         # 设置（AI 配置、系统信息）
├── shared/
│   ├── components/       # 跨域通用组件（CopyButton / MarkdownRenderer）与 ui/ 原语
│   ├── hooks/            # useClipboard
│   ├── api-schema.d.ts   # OpenAPI 生成的 TS 类型（生成物，勿手改，eslint/prettier 忽略）
│   ├── types.ts          # 生成类型的语义别名薄映射（Serialized<T> 还原必选字段）
│   ├── queryKeys.ts      # TanStack Query 查询键单一来源
│   ├── queryClient.ts    # STALE_TIME / QUERY_DEFAULTS
│   ├── constants.ts      # 跨 feature 共享常量（PAGE_SIZE）
│   ├── api.ts            # fetch 封装
│   └── utils.ts          # cn / uniqueFiles
├── components/           # 仅剩跨 feature 的通用组件（ResourceThumb / media / viewer）
├── lib/m2/               # M2/skin 二进制解析（纯函数，禁止 React）
├── pages/                # 页面组件（只做组装，逻辑落 features）
└── index.css / prototype.css   # 设计 token 与语义类
```

## 3. 开发命令

```bash
npm install
npm run dev          # 开发服务器
npm run build        # tsc && vite build
npm run type-check   # tsc --noEmit
npm run lint         # eslint（9 flat config：eslint.config.js），--max-warnings 0
npm run format       # prettier --write（.prettierrc：printWidth 100）
npm run gen:api      # 由 ../../backend/openapi.json 重生成 src/shared/api-schema.d.ts（契约变更后必跑）
npm test             # vitest run（纯函数层测试，同目录 *.test.ts）
```

> 测试只覆盖纯逻辑（`src/lib/**`、`features/*/lib/**`、`shared/*.ts` 等），
> UI 行为仍依赖人工与桌面端实测。

## 4. 前端规范

### 组件组织

- 一个组件一个文件，函数组件，文件名 PascalCase；hook 文件 `useXxx.ts` 只放在 `hooks/`；
  其余模块（lib、常量、types、api）一律 camelCase，不用 barrel 中转导出（唯一例外：
  `src/lib/m2/{animation,parser}/index.ts` 门面，仅用于保持既有 `./animation` / `./parser`
  导入路径稳定）。
- 业务组件放 `features/<业务>/`：feature 固定 `components/` `hooks/` `lib/` 三目录，组件子目录
  kebab-case（`resource-detail/`、`resource-table/` 等）；域常量放 `lib/constants.ts` 或
  `lib/constants/` 目录；样式放 `styles/`，只做 `@import` 的入口 CSS（`dist-wow.css`）可留
  feature 根；feature 根不放散落源码文件。跨业务的通用组件放 `components/`，
  与业务无关的通用原语放 `shared/components/ui/`。
- 导入风格：跨目录/跨 feature 一律用 `@/` 别名；同目录兄弟文件与 `src/lib/m2` 内部可用相对路径。
- 常量：跨 feature 共享 → `shared/constants.ts`；域内多文件消费 → 所属 feature `lib/constants.ts`；
  单消费方留定义模块。标量常量与 frozen 配置对象/配置表 UPPER_SNAKE（`PAGE_SIZE`、`STALE_TIME`、
  `PATCH_FLOW_STEPS`），zod schema / context / router / `queryKeys` 等模块级对象 camelCase。
  （完整规则见 `docs/arch/07` §一/§二/§四。）
- 组件超过 300 行考虑拆分。
- **分层由 `eslint-plugin-boundaries` 强制**（规则在 `eslint.config.js`）：
  `app` 可引用任何层；`pages` / `features` / `components` 不得引用 `app`；
  `components` 只能引用 `components` / `shared` / `lib`（不认识具体业务）；
  `shared` 只能引用 `shared` / `lib`；`lib` 只能引用 `lib`（不碰 React / 路由 / Query）；
  feature 之间不得互相引用（例外：`features/auth` 是横切层，`mpq → dbc` 复用列配置）。

### 类型安全

- 所有 props、state、API 响应使用 TypeScript 类型，优先 `interface`。
- **不使用 `any`**（ESLint `no-explicit-any: error` 强制）。后端契约类型链：
  `backend/openapi.json` → `npm run gen:api` → `src/shared/api-schema.d.ts`（生成物，提交仓库，
  勿手改）→ `src/shared/types.ts` 只做语义别名，**禁止手写后端字段**；响应类型经
  `Serialized<T>` 还原 FastAPI 全量序列化语义（`response_model_exclude_unset` 路由与
  `extra="allow"` 模型除外）。字段名保持后端的 snake_case（如 `common_value`），
  不要在前端改成 camelCase。
- `src/shared/resourceSchema.ts` 的 zod 输出类型显式标注为生成类型的子集
  （`z.ZodType<ResourceWire>`），后端字段改名/改型时类型检查即报错。
- tsconfig 开启 `noUncheckedIndexedAccess`：下标读取是 `T | undefined`。
  `src/lib/m2/*` 统一用 `src/lib/m2/access.ts` 的 `atOrThrow`（已做边界检查的
  普通数组，越界即数据损坏）或 `typedAt`（TypedArray 回落 NaN，由既有的
  `Number.isFinite` 守卫过滤）；组件层用显式守卫 / 提前返回，不要用 `!` 断言。
- 类型导入用 `import type`（ESLint `consistent-type-imports` 强制）。
- API 客户端函数集中在 `src/shared/*.ts`（按域分文件），组件不直接写 fetch。

### 样式

- 优先用 Tailwind 工具类；需要复用的视觉模式用 `index.css` 的语义类
  （`.btn` / `.card` / `.badge` / `.data-table` / `.form-input` …）。
- 颜色一律走设计 token（`index.css` 的 CSS 变量 + `tailwind.config.ts` 的映射），
  不要写死十六进制。
- 新增语义类时同步在 `index.css` 里定义，并补上对应的 Tailwind 映射。

### 状态与数据获取

- 服务端状态一律用 TanStack Query（`useQuery` / `useMutation`）。
- 查询 hook 放在 `features/<业务>/hooks/`，错误处理在 hook 层收敛；页面不直接内联 `useQuery`。
- 查询键一律走 `src/shared/queryKeys.ts` 的工厂（禁止内联数组字面量），
  `staleTime` / 默认项用 `src/shared/queryClient.ts` 的 `STALE_TIME` / `QUERY_DEFAULTS`。
- 补丁任务 / 批次 / 报告在 Web 端只读；补丁制作（创建 / 构建 / 发布 / 清理）没有 HTTP 写入口，由 Agent 经 CLI 执行。

### UI 约定

- **通用原语优先**：对话框用 `<Dialog>`（自带 ESC / 遮罩关闭 / 滚动锁），
  徽标用 `<Badge tone="...">`。不要再手写 `fixed inset-0 z-50` 的遮罩层。
- **四态齐全**：每个数据区域都要有 loading / empty / error / success 四种表现，
  空态用 `.empty-state`，错误用 `.badge-danger` 风格的边框条。
- **生产流程卡只读观测**：资源详情页 `ResourceFlowCard` 首屏只给结论（当前步、判定文案、
  `PatchPreviewSummary` 的预检通过 / 错误 / 警告，预检仅 `canWrite` 可见——路由是 admin 专属），
  9 步明细折叠在原生 `<details>` 里；步骤目录从 `patchFlow.ts` 的 `PATCH_FLOW_STEPS`
  **单一常量**取，不要在组件里硬编码步骤数组，也不要往卡片里加刷新 / 展开 DBC 记录 /
  报告查看这类审查交互——逐条审查以 CLI dry-run 计划与校验 / 审计报告为准
  （`docs/workflows/01` §4.1）。
- **关联校验只保留列表**（`RelationshipCheckSection` + `RelationshipChain`，表单实时值就地
  重求值），不要再引入拓扑图；**明细数据**缺省折叠（原生 `<details>`，不要换成 `SectionCard`
  的按钮头——viewer 下 `fieldset[disabled]` 会把按钮一并禁掉）。
- **详情页按类型描述器驱动**：分区清单来自 `shared/resourceTypes.ts` 的
  `RESOURCE_TYPE_REGISTRY.detailSections`；基础信息字段、明细数据 tab 与缺省 tab、
  预览占位等类型差异统一配置在 `features/resources/lib/detailDescriptors.ts`，
  组件只按描述器渲染，禁止写 `resource_type === "mount"` 这类内联分支。
- **资源管理范围 = `MANAGED_RESOURCE_TYPES`**（坐骑 / 宠物 / 变装 / 物品）：页签、列表计数、仪表盘
  统计、最近更新、viewer 权限过滤、详情路由守卫一律按它枚举，不要手写类型数组。NPC 不在
  资源管理露出（预览走资源目录），但仍是后端资源类型：`RESOURCE_TYPE_REGISTRY` /
  描述器按 `RESOURCE_TYPES` 保留其渲染元数据，wire 行总能渲染。
- **资源级 3D 预览**：详情页侧栏与 `/preview/:type/:id` 一律走
  `useResourcePreview`（`GET /api/preview/resource/{type}/{id}`），由后端按资源解析
  模型目录与形态（含变装原生 display），不要直接拿 `model_folder` 调
  `getModelPreview`；贴图替换槽用 `resolvePreviewVariations`，缩放用
  `resourcePreviewScale` / `livePreviewScale`。工具条分两档：详情页侧栏传
  `variant="compact"`（只留重置视角 / 播放暂停，固定自动旋转与站立），完整预览页与
  资源目录页用默认完整分组工具条（视角 / 动画 / 动画 ID）；新控制一律加在完整版，不要往 compact 加。
- **响应式（移动优先）**：断点沿用 Tailwind 默认（`sm 640 / md 768 / lg 1024 / xl 1280`），
  桌面样式用 `lg:` 还原。`< lg` 侧栏改为抽屉 + 顶部移动栏（`AppLayout` 汉堡按钮），
  多栏布局单列堆叠，3D 画布面板给出确定高度（如 `h-[60vh]`）。`.topbar` / `.content` /
  `.tabs` / `.pagination` / `.viewer-container` 等语义类已内置响应式变体，新页面直接复用，
  固定宽高需带 `sm:` / `lg:` 前缀。
- **宽表与弹层**：横向滚动的数据表外层用 `.table-scroll`（`overflow-x-auto overscroll-x-contain`
  + 单元格不折行，避免窄屏把中文挤成竖排；需折行的单元格加 `whitespace-normal`）；长文本表
  （路径表、Markdown 表格）不要套用。弹层宽度用 `max-w-[calc(100vw-1rem)]` 兜底。
- **触控等价**：悬停专属交互必须提供点击等价物；
  触控目标 `< lg` 高度不低于 36px，悬停处理用 `pointerType === "mouse"` 限定避免触屏卡死。
- **资源目录树**：展开 / 选中状态由 `features/files/lib/treeViewState.ts` 按根持久化在
  localStorage（`expanded: null` = 未操作过的「顶层展开」缺省态，首次 toggle / 选中才物化），
  `FolderTree` 是受控组件（`isExpanded` / `onToggle`），节点内不要再放 `useState(expanded)`。
  删除 / 重命名只对 `sources` 根 + 管理员开放（`resources/` 数据目录只读），右键菜单必须有
  「⋯」按钮等价物（顶层条目后端禁止操作，不渲染入口）；成功后经 `treeState.renamed/deleted`
  同步树状态，并失效目录树与「从 YAML 推导」的资源查询（`useFileEntryMutations` 统一收口）。
- **掉落来源 wowdb 跳转**：列表「掉落来源」列与详情「掉落信息」的 `Boss (#entry)` 经
  `DropSourceLink` 链到 acore-wowdb（creature → `/npc/`、gameobject → `/object/`）；站点根地址
  只取 `user.wowdb_base_url`（后端 `/api/auth/me` 与 `/login` 下发），为空或无 entry 时回落纯文本，
  不要手写 wowdb 域名。
- **文案硬编码中文**，项目没有 i18n 框架；不要引入。
- **图标统一用 lucide-react**，不要混用字符图标。

### 3D 渲染

- `ModelViewer` 使用 `@react-three/fiber` + `@react-three/drei`，
  前端原生解析 M2/skin 二进制并直接构建场景渲染（不经过 glTF 中间格式）；渲染口径与取舍见
  `docs/arch/04模型与贴图渲染架构.md` §6.3。
- **材质语义走纯函数**：M2 blendingMode / renderFlags → `lib/m2/material.ts` 的
  `describeBatchMaterial`（结果驻留，引用稳定）→ `createBatchMaterial`；组件里不要手写
  `transparent` / `depthWrite` / blending 分支。每个 skin batch 一个 `M2MaterialMesh`，
  `renderOrder = batch.layer`。
- **保留 M2 法线**：不要对几何体调 `computeVertexNormals()`（抹平硬边）。
- **色彩与光照**：`Canvas` 不设 `flat` / `linear`（默认 ACES + sRGB），贴图必须标
  `SRGBColorSpace` 且走 `getBlpPreviewUrl(path, undefined, true)` 无损端点；IBL / 三点光 /
  接触阴影在 `SceneLighting.tsx`，参数集中在 `viewer/constants.ts`，不要散落到组件。
- **取景走 `lib/m2/camera.ts`**：`computeModelBox` + `frameModel`；预设视角按 M2 轴
  （+X 前 / +Y 左 / +Z 上）定义，不要直接写 Three 空间向量；M2 轴语义见 `lib/m2/coordinates.ts`。
- 骨骼绑定只在 `[skeleton, rootBone]` 变化时做一次，不要让贴图切换触发重绑。
- 渲染失败时自动降级为 `AssetFileTree` + `TextureViewer`。
- 高清贴图异步加载，避免阻塞首屏。

## 5. 任务完成后检查清单

1. **类型检查**：`npm run type-check`
2. **构建验证**：`npm run build`
3. **代码质量**：`npm run lint` 与 `npm run format:check`
4. **单元测试**：`npm test`
5. **验证**：在浏览器中测试功能正常（不要只看编译通过）
