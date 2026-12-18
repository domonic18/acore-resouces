# acore-resouces Desktop - Claude Code AI 上下文文件

> 本目录规则是对项目根 [CLAUDE.md](../../CLAUDE.md) 通用规则的补充。请先阅读根目录通用规则。

## 1. 技术栈与入口

- **运行时**: Electron 33+（主进程 TypeScript → CommonJS，`tsc` 输出到 `dist/`）
- **打包**: electron-builder（`electron-builder.yml`）
- **入口**: `src/main.ts`（窗口、后端进程托管、菜单、IPC）、`src/preload.ts`
  （`contextBridge` 暴露 `desktopAPI`）
- **后端托管**: `main.ts` 启动 `ACORE_BACKEND_COMMAND`（默认 `uv run --project backend
  uvicorn app.main:app --port 8000`），并轮询 `${ACORE_BACKEND_URL}/health`；
  响应 JSON 的 `app` 字段必须等于 `acore-resouces` 才视为后端就绪
  （拒绝误认占用同端口的其它进程）。可覆盖环境变量：`ACORE_BACKEND_COMMAND` /
  `ACORE_BACKEND_URL` / `ACORE_FRONTEND_URL`（默认 `http://localhost:5173`）。

## 2. 命令

```bash
npm ci             # 安装依赖
npm run type-check # tsc --noEmit
npm run lint       # eslint 9 flat config（eslint.config.mjs），--max-warnings 0
npm run build      # tsc（编译到 dist/）
npm run dev        # tsc && electron .
npm run dist       # tsc && electron-builder
```

## 3. 安全不变量（改动 main.ts 时不得放松）

- `webSecurity: true`，`contextIsolation: true`，`nodeIntegration: false`。
- `setWindowOpenHandler` 一律 `{ action: 'deny' }`；http(s) 外链经
  `shell.openExternal` 交给系统浏览器，非 http(s) 一律忽略。
- `will-navigate` 白名单：`file:` 协议，以及 hostname 为 `localhost` / `127.0.0.1`
  的 http(s)（开发服务器）。其余导航 `event.preventDefault()`。
- 渲染进程不直接碰 Node / Electron API，只经 `preload.ts` 暴露的 `desktopAPI`。

## 4. 加载方式

- 开发态（`!app.isPackaged`）：`loadURL(ACORE_FRONTEND_URL)` 并打开 DevTools。
- 打包态（`app.isPackaged`）：`loadFile(web/dist/index.html)`；前端构建需使用相对资源
  路径且路由支持 file:// 才能正常加载（当前 web 构建仍是绝对 `/assets` 路径，
  打包态加载属已知遗留，验证时请以开发态为准并向用户说明）。

## 5. 任务完成后检查清单

1. `npm run type-check`
2. `npm run lint`
3. 桌面端行为（窗口加载、外链、重启后端菜单）需用户本机手测确认。
