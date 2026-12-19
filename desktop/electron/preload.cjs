/**
 * P3-1 preload：只暴露白名单能力。
 *
 * 用 sendSync 拿 bootstrap（token/port），避免 sandbox 下读取 argv 的兼容问题。
 */

const { contextBridge, ipcRenderer } = require("electron");

let boot = { token: "", port: 0, dev: false };
try {
  boot = ipcRenderer.sendSync("agentcut:bootstrap") || boot;
} catch {
  /* 保留空值，页面会显示启动错误 */
}

contextBridge.exposeInMainWorld("agentcut", {
  token: boot.token || "",
  port: boot.port || 0,
  dev: Boolean(boot.dev),
  platform: process.platform,
  info: () => ipcRenderer.invoke("agentcut:info"),
  openLogs: () => ipcRenderer.invoke("agentcut:openLogs"),
  relaunchSidecar: () => ipcRenderer.invoke("agentcut:relaunchSidecar"),
  openExternal: (url) => ipcRenderer.invoke("agentcut:openExternal", String(url)),
  projectDialog: (mode) => ipcRenderer.invoke(
    "agentcut:projectDialog", String(mode || "open")),
  showInFolder: (target) => ipcRenderer.invoke(
    "agentcut:showInFolder", String(target || "")),
  onMenu: (handler) => {
    if (typeof handler !== "function") return () => {};
    const listener = (_event, payload) => handler(payload);
    ipcRenderer.on("agentcut:menu", listener);
    return () => ipcRenderer.removeListener("agentcut:menu", listener);
  },
  onOpenPath: (handler) => {
    if (typeof handler !== "function") return () => {};
    const listener = (_event, target) => handler(String(target || ""));
    ipcRenderer.on("agentcut:openPath", listener);
    return () => ipcRenderer.removeListener("agentcut:openPath", listener);
  },
  consumeOpenPath: () => ipcRenderer.invoke("agentcut:consumeOpenPath"),
  ready: () => ipcRenderer.send("agentcut:ready"),
  concatStatus: () => ipcRenderer.invoke("agentcut:concatStatus"),
  ensureConcat: () => ipcRenderer.invoke("agentcut:ensureConcat"),
  onConcatProgress: (handler) => {
    if (typeof handler !== "function") return () => {};
    const listener = (_event, payload) => handler(payload);
    ipcRenderer.on("agentcut:concatProgress", listener);
    return () => ipcRenderer.removeListener("agentcut:concatProgress", listener);
  },
});
