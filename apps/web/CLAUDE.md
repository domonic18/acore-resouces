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

> **没有引入 shadcn/ui**。依赖里只有 `@radix-ui/react-tooltip`（仅用于 TooltipProvider）。
> 通用组件原语在 `src/shared/components/ui/`（`Dialog` / `Badge`），
> 其余组件用 `src/index.css` + `src/prototype.css` 里的语义类。

## 2. 项目结构

```
apps/web/src/
├── app/                  # 路由与入口
│   └── router.tsx        # createBrowserRouter，唯一的路由表
├── features/
│   ├── resources/        # 资源业务（列表 / 详情 / 只读补丁流程面板）
│   │   ├── components/
│   │   ├── hooks/
│   │   └── lib/          # 业务常量与纯函数
│   ├── dbc/              # DBC 查看器
│   └── mpq/              # MPQ 查看器
├── shared/
│   ├── components/ui/    # 通用原语（Dialog / Badge / LogoIcon）
│   ├── api-schema.d.ts   # OpenAPI 生成的 TS 类型（生成物，勿手改，eslint/prettier 忽略）
│   ├── types.ts          # 生成类型的语义别名薄映射（Serialized<T> 还原必选字段）
│   ├── api.ts            # fetch 封装
│   └── utils.ts          # cn / uniqueFiles
├── components/           # 跨 feature 的通用组件（badges / form / table / cards）
├── pages/                # 页面组件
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
```

> **没有 `npm run test`**——前端尚未引入 vitest，UI 行为依赖人工与桌面端实测。

## 4. 前端规范

### 组件组织

- 一个组件一个文件，函数组件，文件名 PascalCase。
- 业务组件放 `features/<业务>/`，跨业务的通用组件放 `components/`，
  与业务无关的通用原语放 `shared/components/ui/`。
- 组件超过 300 行考虑拆分。
- **分层由 `eslint-plugin-boundaries` 强制**（规则在 `eslint.config.js`）：
  `app` 可引用任何层；`pages` / `features` / `components` 不得引用 `app`；
  `shared` 只能引用 `shared` / `lib`；`lib` 只能引用 `lib`；
  feature 之间不得互相引用（例外：`features/auth` 是横切层，`mpq → dbc` 复用列配置）。

### 类型安全

- 所有 props、state、API 响应使用 TypeScript 类型，优先 `interface`。
- **不使用 `any`**（ESLint `no-explicit-any: error` 强制）。后端契约类型链：
  `backend/openapi.json` → `npm run gen:api` → `src/shared/api-schema.d.ts`（生成物，提交仓库，
  勿手改）→ `src/shared/types.ts` 只做语义别名，**禁止手写后端字段**；响应类型经
  `Serialized<T>` 还原 FastAPI 全量序列化语义（`response_model_exclude_unset` 路由与
  `extra="allow"` 模型除外）。字段名保持后端的 snake_case（如 `common_value`），
  不要在前端改成 camelCase。
- `src/shared/resource-schema.ts` 的 zod 输出类型显式标注为生成类型的子集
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
- 查询 hook 放在 `features/<业务>/hooks/`，错误处理在 hook 层收敛。
- 补丁任务 / 批次 / 报告在 Web 端只读；补丁制作（创建 / 构建 / 发布 / 清理）没有 HTTP 写入口，由 Agent 经 CLI 执行。

### UI 约定

- **通用原语优先**：对话框用 `<Dialog>`（自带 ESC / 遮罩关闭 / 滚动锁），
  徽标用 `<Badge tone="...">`。不要再手写 `fixed inset-0 z-50` 的遮罩层。
- **四态齐全**：每个数据区域都要有 loading / empty / error / success 四种表现，
  空态用 `.empty-state`，错误用 `.badge-danger` 风格的边框条。
- **流程步骤条**：资源详情页 `MountFlowStepper` 的步骤从 `patch-flow.ts` 的
  `PATCH_FLOW_STEPS` **单一常量**取，不要在组件里硬编码步骤数组。
- **文案硬编码中文**，项目没有 i18n 框架；不要引入。
- 图标统一用 lucide-react，不要混用字符图标。

### 3D 渲染

- `ModelViewer` 使用 `@react-three/fiber` + `@react-three/drei`，
  前端原生解析 M2/skin 二进制并直接构建 `THREE.Group` 渲染（不经过 glTF 中间格式）。
- 渲染失败时自动降级为 `AssetFileTree` + `TextureViewer`。
- 高清贴图异步加载，避免阻塞首屏。

## 5. 任务完成后检查清单

1. **类型检查**：`npm run type-check`
2. **构建验证**：`npm run build`
3. **代码质量**：`npm run lint`
4. **验证**：在浏览器中测试功能正常（不要只看编译通过）
