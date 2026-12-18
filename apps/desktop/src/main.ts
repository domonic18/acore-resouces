import { app, BrowserWindow, ipcMain, Menu, dialog, shell } from 'electron';
import { spawn, type ChildProcess } from 'child_process';
import path from 'path';
import fs from 'fs';

let mainWindow: BrowserWindow | null = null;
let backendProcess: ChildProcess | null = null;

const PROJECT_ROOT = path.resolve(__dirname, '..', '..', '..');
const BACKEND_COMMAND =
  process.env.ACORE_BACKEND_COMMAND || 'uv run --project backend uvicorn app.main:app --port 8000';
const BACKEND_URL = process.env.ACORE_BACKEND_URL || 'http://localhost:8000';
const FRONTEND_DEV_URL = process.env.ACORE_FRONTEND_URL || 'http://localhost:5173';
// `/health` 响应里的 app 标识：只有它匹配才算本项目的后端，防止误认别的进程。
const BACKEND_APP_ID = 'acore-resouces';
const NAVIGATION_HOSTS = new Set(['localhost', '127.0.0.1']);

function getAppVersion(): string {
  const versionFile = path.join(PROJECT_ROOT, 'VERSION');
  if (fs.existsSync(versionFile)) {
    return fs.readFileSync(versionFile, 'utf-8').trim();
  }
  return app.getVersion() || '0.1.0';
}

const APP_VERSION = getAppVersion();

function log(message: string) {
  const ts = new Date().toISOString();
  console.log(`[${ts}] ${message}`);
}

function isBackendHealth(body: unknown): boolean {
  if (typeof body !== 'object' || body === null) return false;
  const { status, app: appId } = body as { status?: unknown; app?: unknown };
  return status === 'ok' && appId === BACKEND_APP_ID;
}

async function waitForBackend(timeoutMs = 30000): Promise<void> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(`${BACKEND_URL}/health`);
      if (res.ok && isBackendHealth(await res.json())) return;
    } catch {
      // 后端尚未就绪
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(
    `${timeoutMs}ms 内未发现 ${BACKEND_APP_ID} 后端（${BACKEND_URL}/health 无匹配的 app 身份标识）`,
  );
}

function startBackend(): void {
  if (backendProcess) return;

  const [command, ...args] = BACKEND_COMMAND.split(' ');
  log(`启动后端: ${BACKEND_COMMAND} (cwd: ${PROJECT_ROOT})`);
  backendProcess = spawn(command, args, {
    cwd: PROJECT_ROOT,
    shell: false,
    stdio: 'pipe',
  });

  backendProcess.stdout?.on('data', (data: Buffer) => {
    log(`[backend] ${data.toString().trim()}`);
  });

  backendProcess.stderr?.on('data', (data: Buffer) => {
    log(`[backend:err] ${data.toString().trim()}`);
  });

  backendProcess.on('exit', (code) => {
    log(`后端进程退出，代码: ${code}`);
    backendProcess = null;
  });
}

function stopBackend(): void {
  if (!backendProcess) return;
  log('停止后端进程');
  backendProcess.kill('SIGTERM');
  backendProcess = null;
}

async function restartBackend(): Promise<void> {
  stopBackend();
  await new Promise((resolve) => setTimeout(resolve, 500));
  startBackend();
  await waitForBackend();
}

function isAllowedNavigationUrl(rawUrl: string): boolean {
  try {
    const url = new URL(rawUrl);
    if (url.protocol === 'file:') return true;
    return (
      (url.protocol === 'http:' || url.protocol === 'https:') && NAVIGATION_HOSTS.has(url.hostname)
    );
  } catch {
    return false;
  }
}

function openExternalUrl(rawUrl: string): void {
  try {
    const url = new URL(rawUrl);
    if (url.protocol !== 'http:' && url.protocol !== 'https:') {
      log(`忽略非 http(s) 外链: ${rawUrl}`);
      return;
    }
    void shell.openExternal(url.toString()).catch((err: unknown) => {
      log(`打开外链失败: ${err instanceof Error ? err.message : String(err)}`);
    });
  } catch {
    log(`忽略非法外链: ${rawUrl}`);
  }
}

function createWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1400,
    height: 900,
    title: `探险者宝库 v${APP_VERSION}`,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      webSecurity: true,
    },
  });

  // 新窗口请求一律拒绝；http(s) 链接交给系统浏览器。
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    openExternalUrl(url);
    return { action: 'deny' };
  });
  // 页面内导航只允许本机开发服务器与打包后的 file://。
  mainWindow.webContents.on('will-navigate', (event, url) => {
    if (isAllowedNavigationUrl(url)) return;
    event.preventDefault();
    log(`拒绝导航到外部地址: ${url}`);
  });

  if (app.isPackaged) {
    mainWindow.loadFile(path.join(__dirname, '..', '..', 'web', 'dist', 'index.html'));
  } else {
    mainWindow.loadURL(FRONTEND_DEV_URL);
    mainWindow.webContents.openDevTools();
  }

  const template: Electron.MenuItemConstructorOptions[] = [
    {
      label: '视图',
      submenu: [
        { label: '刷新', accelerator: 'CmdOrCtrl+R', click: () => mainWindow?.webContents.reload() },
        { label: '开发者工具', accelerator: 'F12', click: () => mainWindow?.webContents.toggleDevTools() },
      ],
    },
    {
      label: '后端',
      submenu: [
        { label: '重启后端', click: async () => {
          try {
            await restartBackend();
            await dialog.showMessageBox(mainWindow!, { message: '后端已重启' });
          } catch (err) {
            await dialog.showErrorBox('重启失败', err instanceof Error ? err.message : String(err));
          }
        }},
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

app.whenReady().then(async () => {
  startBackend();
  try {
    await waitForBackend();
  } catch (err) {
    dialog.showErrorBox('后端启动失败', err instanceof Error ? err.message : String(err));
  }
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  stopBackend();
  if (process.platform !== 'darwin') app.quit();
});

ipcMain.handle('backend:restart', async () => {
  await restartBackend();
  return { ok: true };
});

ipcMain.handle('app:version', () => app.getVersion());
