/**
 * P3-1 Electron 主进程。
 *
 * 职责：
 *   · 创建窗口、加载 web/dist（由 sidecar 托管）；
 *   · 生成一次性 token，spawn `agentcut serve`，健康检查；
 *   · 退出时清理 sidecar 进程树；
 *   · 最小 IPC：bootstrap / 打开日志 / 重启服务 / 外部链接。
 *
 * 安全：contextIsolation=true、nodeIntegration=false、sandbox=true；
 * 只通过 preload 暴露白名单方法。
 */

import { app, BrowserWindow, dialog, ipcMain, Menu, session, shell }
  from "electron";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { Sidecar, findFreePort, waitForHealth } from "./sidecar.mjs";
import { concatStatus, ensureConcat } from "./concat.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PROJECT_ROOT = path.resolve(__dirname, "..", "..");
// Electron 45 的 app.isPackaged 在 `electron.exe .` 下也可能是 true，
// 用 app.asar 是否存在判定更可靠。
const PACKAGED = fs.existsSync(path.join(process.resourcesPath, "app.asar"));
const WEB_DIR = PACKAGED
  ? path.join(process.resourcesPath, "web")
  : path.join(PROJECT_ROOT, "web", "dist");
const CONCAT_MANIFEST = process.env.AGENTCUT_CONCAT_MANIFEST
  || (PACKAGED
    ? path.join(process.resourcesPath, "concat-manifest.json")
    : path.join(__dirname, "..", "packaging", "concat-manifest.json"));
const SPLASH = path.join(__dirname, "splash.html");
const PRELOAD = path.join(__dirname, "preload.cjs");

const isDev = process.argv.includes("--dev");
const isSmoke = process.argv.includes("--smoke");
const isSmokeWindow = process.argv.includes("--smoke-window");
const DEV_URL = "http://localhost:5173/";
const DEV_PORT = 8765;

let token = "";
let port = 0;
let sidecar = null;
let mainWindow = null;
let logsDir = "";
let quitting = false;
let bootError = "";
let pendingOpenPath = "";
let rendererReady = false;

app.setName("AgentCut");

function stamp() {
  return new Date().toISOString().replace(/[:.]/g, "-");
}

/** 从命令行参数里找 `.agentcut` 包或 `project.ir.json`（文件关联/拖入）。 */
function extractOpenPath(argv) {
  for (const raw of argv || []) {
    if (!raw || raw.startsWith("-")) continue;
    const value = String(raw).replace(/^"|"$/g, "");
    if (!/\.agentcut[\\/]?$/i.test(value) && !/project\.ir\.json$/i.test(value)) {
      continue;
    }
    try {
      const full = path.resolve(value);
      if (fs.existsSync(full)) return full;
    } catch {
      /* 忽略非法路径 */
    }
  }
  return "";
}

function flushOpenPath() {
  if (!pendingOpenPath || !rendererReady) return;
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const url = mainWindow.webContents.getURL();
  if (!url || url.startsWith("file:")) return; // 启动画面阶段先等一等
  mainWindow.webContents.send("agentcut:openPath", pendingOpenPath);
  pendingOpenPath = "";
}

function sendOpenPath(target) {
  if (!target) return;
  pendingOpenPath = target;
  flushOpenPath();
}

function ensureWebBuild() {
  if (isDev) return;
  if (!fs.existsSync(path.join(WEB_DIR, "index.html"))) {
    throw new Error(
      `前端未构建：${WEB_DIR}（packaged=${PACKAGED}）；` +
      "请先运行 cd web && npm run build");
  }
}

function createSidecar() {
  sidecar = new Sidecar({
    python: process.env.AGENTCUT_PYTHON || "python",
    projectRoot: PROJECT_ROOT,
    resourcesPath: PACKAGED ? process.resourcesPath : "",
    port,
    token,
    webDir: WEB_DIR,
    logFile: path.join(logsDir, `sidecar-${stamp()}.log`),
    onExit: (code, signal) => {
      if (quitting) return;
      if (isSmoke || isSmokeWindow) {
        // CI 上没有桌面会话，弹框会永久阻塞；直接以失败退出。
        console.log(`P3-1 SMOKE SIDECAR EXIT code=${code} signal=${signal}`);
        console.log(dumpSidecarLog());
        app.exit(1);
        return;
      }
      dialog.showErrorBox(
        "AgentCut 服务已退出",
        `sidecar 异常退出（code=${code}, signal=${signal}）。\n` +
        `日志目录：${logsDir}\n可在“文件 → 重新启动服务”重试。`);
    },
  });
}

function applyCsp() {
  if (isDev) return;
  session.defaultSession.webRequest.onHeadersReceived(
    (details, callback) => {
      if (!details.url.startsWith("http://127.0.0.1:")) {
        callback({ responseHeaders: details.responseHeaders });
        return;
      }
      callback({
        responseHeaders: {
          ...details.responseHeaders,
          "Content-Security-Policy": [
            "default-src 'self'; script-src 'self'; " +
            "style-src 'self' 'unsafe-inline'; " +
            "img-src 'self' data: blob:; media-src 'self' blob:; " +
            "connect-src 'self'; font-src 'self' data:",
          ],
        },
      });
    });
}

function webPrefs() {
  return {
    preload: PRELOAD,
    contextIsolation: true,
    nodeIntegration: false,
    sandbox: true,
    spellcheck: false,
    devTools: isDev,
  };
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1280,
    minHeight: 800,
    show: false,
    backgroundColor: "#0f1115",
    title: "AgentCut",
    webPreferences: webPrefs(),
  });
  mainWindow.once("ready-to-show", () => mainWindow?.show());
  mainWindow.on("closed", () => {
    mainWindow = null;
    rendererReady = false;
  });
  mainWindow.webContents.on("did-finish-load", () => {
    // 页面刷新后重新等渲染进程握手，避免事件发给旧上下文。
    rendererReady = false;
    flushOpenPath();
  });

  mainWindow.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  mainWindow.webContents.on("will-navigate", (event, url) => {
    const allowed = [DEV_URL, sidecar?.url].filter(Boolean);
    if (!allowed.some((base) => url.startsWith(base))) {
      event.preventDefault();
    }
  });

  mainWindow.loadFile(SPLASH);
}

async function boot() {
  logsDir = path.join(app.getPath("userData"), "logs");
  fs.mkdirSync(logsDir, { recursive: true });
  if (PACKAGED && !process.env.AGENTCUT_HOME) {
    // 安装包不能写安装目录：素材库/任务/设置统一放 userData。
    process.env.AGENTCUT_HOME = path.join(app.getPath("userData"), "home");
  }

  token = crypto.randomBytes(24).toString("hex");
  port = isDev ? DEV_PORT : await findFreePort(8765);
  ensureWebBuild();
  createSidecar();
  await sidecar.start();
  // CI 上首次拉起 sidecar 要过磁盘缓存与安全软件，超时给宽一些；
  // 可用 AGENTCUT_HEALTH_TIMEOUT_MS 覆盖（毫秒）。
  const envTimeout = Number(process.env.AGENTCUT_HEALTH_TIMEOUT_MS || 0);
  const timeoutMs = envTimeout > 0 ? envTimeout : (isSmoke ? 120000 : 30000);
  return waitForHealth({ port, token, timeoutMs });
}

async function relaunchSidecar() {
  if (!sidecar) return false;
  try {
    await sidecar.stop();
    await sidecar.start();
    await waitForHealth({ port, token, timeoutMs: 30000 });
    if (mainWindow) {
      await mainWindow.loadURL(isDev ? DEV_URL : sidecar.url);
    }
    return true;
  } catch (err) {
    bootError = String(err);
    if (mainWindow) {
      await mainWindow.loadFile(SPLASH, { query: { error: bootError } });
    }
    return false;
  }
}

function bindIpc() {
  ipcMain.on("agentcut:bootstrap", (event) => {
    event.returnValue = { token, port, dev: isDev };
  });

  ipcMain.handle("agentcut:info", () => ({
    token, port, dev: isDev, version: app.getVersion(),
    platform: process.platform,
    baseUrl: sidecar?.url || "",
    logsDir,
  }));

  ipcMain.handle("agentcut:openLogs", async () => {
    if (!logsDir) return false;
    await shell.openPath(logsDir);
    return true;
  });

  ipcMain.handle("agentcut:relaunchSidecar", relaunchSidecar);

  ipcMain.handle("agentcut:projectDialog", async (_event, mode) => {
    const aliases = { new: "newParent", saveAs: "saveAsParent" };
    const kind = aliases[String(mode || "open")] || String(mode || "open");
    const titles = {
      open: "打开 AgentCut 项目",
      newParent: "选择新项目存放位置",
      saveAsParent: "选择另存位置",
      importSource: "选择 Concat 工程目录（含 project.ir.json）",
      mediaFile: "选择口播视频",
    };
    if (!titles[kind]) return null;
    const isFile = kind === "mediaFile";
    const result = await dialog.showOpenDialog(mainWindow, {
      title: titles[kind],
      buttonLabel: kind === "open" || isFile ? "打开" : "选择",
      properties: isFile ? ["openFile"] : ["openDirectory", "createDirectory"],
      ...(isFile
        ? {
            filters: [
              { name: "视频", extensions: ["mp4", "mov", "mkv", "webm", "m4v", "avi"] },
              { name: "全部文件", extensions: ["*"] },
            ],
          }
        : {}),
    });
    if (result.canceled || !result.filePaths.length) return null;
    return result.filePaths[0];
  });

  ipcMain.handle("agentcut:consumeOpenPath", () => {
    const value = pendingOpenPath;
    pendingOpenPath = "";
    return value;
  });

  ipcMain.on("agentcut:ready", () => {
    rendererReady = true;
    flushOpenPath();
  });

  ipcMain.handle("agentcut:showInFolder", async (_event, target) => {
    try {
      const p = path.resolve(String(target || ""));
      if (!target || !fs.existsSync(p)) return false;
      shell.showItemInFolder(p);
      return true;
    } catch {
      return false;
    }
  });

  ipcMain.handle("agentcut:openExternal", async (_event, url) => {
    try {
      const parsed = new URL(String(url));
      if (!["http:", "https:"].includes(parsed.protocol)) return false;
      await shell.openExternal(parsed.toString());
      return true;
    } catch {
      return false;
    }
  });

  ipcMain.handle("agentcut:concatStatus", () => concatStatus({
    manifestPath: CONCAT_MANIFEST,
    targetDir: path.join(app.getPath("userData"), "concat"),
  }));

  ipcMain.handle("agentcut:ensureConcat", async (event) => {
    const result = await ensureConcat({
      manifestPath: CONCAT_MANIFEST,
      targetDir: path.join(app.getPath("userData"), "concat"),
      onProgress: (payload) => {
        if (!event.sender.isDestroyed()) {
          event.sender.send("agentcut:concatProgress", payload);
        }
      },
    });
    if (result.ok && result.binary) {
      process.env.CONCAT_BIN = result.binary;
      await relaunchSidecar();
    }
    return result;
  });
}

function sendMenu(action) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send("agentcut:menu", { action });
  }
}

function buildMenu() {
  const template = [
    ...(process.platform === "darwin" ? [{ role: "appMenu" }] : []),
    {
      label: "文件",
      submenu: [
        {
          label: "新建项目…",
          accelerator: "CmdOrCtrl+N",
          click: () => sendMenu("project:new"),
        },
        {
          label: "打开项目…",
          accelerator: "CmdOrCtrl+O",
          click: () => sendMenu("project:open"),
        },
        {
          label: "导入 Concat 工程…",
          click: () => sendMenu("project:import"),
        },
        { type: "separator" },
        {
          label: "保存",
          accelerator: "CmdOrCtrl+S",
          click: () => sendMenu("project:save"),
        },
        {
          label: "另存为…",
          accelerator: "CmdOrCtrl+Shift+S",
          click: () => sendMenu("project:save-as"),
        },
        { type: "separator" },
        {
          label: "重新启动服务",
          click: () => relaunchSidecar(),
        },
        {
          label: "打开日志目录",
          click: () => logsDir && shell.openPath(logsDir),
        },
        { type: "separator" },
        { role: "quit", label: "退出" },
      ],
    },
    {
      label: "视图",
      submenu: [
        { role: "reload", label: "刷新" },
        { role: "forceReload", label: "强制刷新" },
        { role: "toggleDevTools", label: "开发者工具" },
        { type: "separator" },
        { role: "resetZoom" },
        { role: "zoomIn" },
        { role: "zoomOut" },
      ],
    },
    {
      label: "帮助",
      submenu: [
        {
          label: "关于 AgentCut",
          click: () => dialog.showMessageBox({
            title: "AgentCut",
            message: `AgentCut ${app.getVersion()}`,
            detail: `Electron 桌面壳\nsidecar: ${sidecar?.url || "未启动"}\n`
                    + `日志: ${logsDir}`,
          }),
        },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

async function runSmoke() {
  const started = Date.now();
  try {
    const health = await boot();
    console.log("P3-1 SMOKE OK " + JSON.stringify({
      port, version: health.version, name: health.name,
      token: `${token.slice(0, 6)}…`, ms: Date.now() - started,
    }));
    await sidecar.stop();
    app.exit(0);
  } catch (err) {
    // 打包态没有控制台，只走 stderr 在 CI 上可能读不到；同时打 stdout。
    console.log("P3-1 SMOKE FAIL " + ((err && (err.stack || err.message)) || err)
      + ` (ms=${Date.now() - started})`);
    console.error("P3-1 SMOKE FAIL", err);
    console.log(dumpSidecarLog());
    try { await sidecar?.stop(); } catch { /* ignore */ }
    app.exit(1);
  }
}

/** 取最近一个 sidecar 日志的尾部，失败时用来定位原因。 */
function dumpSidecarLog(limit = 40) {
  try {
    const files = fs.readdirSync(logsDir)
      .filter((name) => name.startsWith("sidecar-"))
      .map((name) => path.join(logsDir, name))
      .sort((a, b) => fs.statSync(b).mtimeMs - fs.statSync(a).mtimeMs);
    if (!files.length) return "P3-1 SMOKE LOG (无 sidecar 日志)";
    const lines = fs.readFileSync(files[0], "utf8").split(/\r?\n/);
    return `P3-1 SMOKE LOG ${files[0]}\n`
      + lines.slice(-limit).join("\n");
  } catch (err) {
    return `P3-1 SMOKE LOG (读取失败：${err})`;
  }
}

async function runSmokeWindow() {
  let win = null;
  try {
    await boot();
    win = new BrowserWindow({
      width: 1440, height: 900, show: false,
      webPreferences: webPrefs(),
    });
    await win.loadURL(sidecar.url);
    await new Promise((resolve) => setTimeout(resolve, 1200));
    const info = await win.webContents.executeJavaScript(`(async () => {
      const root = document.getElementById('root');
      const token = window.agentcut && window.agentcut.token;
      let api = null;
      try {
        const res = await fetch('/api/health', {
          headers: token ? { 'X-AgentCut-Token': token } : {},
        });
        api = res.status;
      } catch (err) {
        api = String(err);
      }
      return {
        title: document.title,
        hasRoot: !!root,
        rootChildren: root ? root.children.length : 0,
        hasBridge: !!token,
        port: window.agentcut ? window.agentcut.port : 0,
        api,
      };
    })()`);
    console.log("P3-1 WINDOW OK " + JSON.stringify(info));
    win.destroy();
    await sidecar.stop();
    app.exit(0);
  } catch (err) {
    console.error("P3-1 WINDOW FAIL", err);
    try { win?.destroy(); } catch { /* ignore */ }
    try { await sidecar?.stop(); } catch { /* ignore */ }
    app.exit(1);
  }
}

async function runApp() {
  try {
    await boot();
    if (mainWindow) {
      await mainWindow.loadURL(isDev ? DEV_URL : sidecar.url);
      flushOpenPath();
    }
  } catch (err) {
    bootError = String(err);
    console.error("启动失败", err);
    if (mainWindow) {
      await mainWindow.loadFile(SPLASH, { query: { error: bootError } });
    }
    dialog.showErrorBox(
      "AgentCut 启动失败",
      `${bootError}\n\n日志目录：${logsDir || "未创建"}`);
  }
}

pendingOpenPath = extractOpenPath(process.argv.slice(1));

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", (_event, commandLine) => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
    sendOpenPath(extractOpenPath(commandLine));
  });

  app.whenReady().then(async () => {
    applyCsp();
    bindIpc();
    if (isSmoke) {
      await runSmoke();
      return;
    }
    if (isSmokeWindow) {
      await runSmokeWindow();
      return;
    }
    createWindow();
    buildMenu();
    await runApp();
    app.on("activate", () => {
      if (BrowserWindow.getAllWindows().length === 0) {
        createWindow();
        runApp();
      }
    });
  });
}

app.on("window-all-closed", () => {
  app.quit();
});

app.on("before-quit", async (event) => {
  if (quitting) return;
  event.preventDefault();
  quitting = true;
  try {
    await sidecar?.stop();
  } finally {
    app.quit();
  }
});
