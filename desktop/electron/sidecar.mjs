/**
 * P3-1 sidecar 管理：找空闲端口、spawn `agentcut serve`、健康检查、优雅退出。
 *
 * 这个模块不依赖 Electron，便于用 `node --test` 单测。
 */

import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";

export function findFreePort(start = 8765, attempts = 20,
                             host = "127.0.0.1") {
  return new Promise((resolve, reject) => {
    let port = start;
    let left = attempts;
    const tryPort = () => {
      if (left <= 0) {
        reject(new Error(`没有可用端口（从 ${start} 试了 ${attempts} 个）`));
        return;
      }
      left -= 1;
      const server = net.createServer();
      server.unref();
      server.once("error", (err) => {
        if (err && err.code === "EADDRINUSE") {
          port += 1;
          tryPort();
          return;
        }
        reject(err);
      });
      server.listen(port, host, () => {
        const picked = server.address().port;
        server.close(() => resolve(picked));
      });
    };
    tryPort();
  });
}

export function buildServeArgs({ host = "127.0.0.1", port, token,
                                 webDir, location,
                                 prefix = ["-m", "agentcut"] } = {}) {
  const args = [...prefix, "serve",
                "--host", host, "--port", String(port)];
  if (token) args.push("--token", token);
  if (webDir) args.push("--web-dir", webDir);
  if (location) args.push("--location", location);
  return args;
}

/**
 * 选择后端可执行文件：
 *   1. `AGENTCUT_SIDECAR_EXE`（显式指定）；
 *   2. 安装包 `resources/sidecar/agentcut-server.exe`；
 *   3. 开发机 `python -m agentcut`。
 */
export function resolveBackend({ projectRoot, resourcesPath, env = process.env } = {}) {
  const exeName = process.platform === "win32"
    ? "agentcut-server.exe" : "agentcut-server";
  const candidates = [
    env.AGENTCUT_SIDECAR_EXE,
    resourcesPath ? path.join(resourcesPath, "sidecar", exeName) : "",
  ].filter(Boolean);
  for (const candidate of candidates) {
    try {
      if (fs.existsSync(candidate)) {
        return { command: candidate, prefix: [], packaged: true };
      }
    } catch {
      /* 忽略非法路径 */
    }
  }
  return {
    command: env.AGENTCUT_PYTHON || "python",
    prefix: ["-m", "agentcut"],
    packaged: false,
    cwd: projectRoot,
  };
}

export async function waitForHealth({ port, token, host = "127.0.0.1",
                                      timeoutMs = 30000,
                                      intervalMs = 250 } = {}) {
  const url = `http://${host}:${port}/api/health`;
  const started = Date.now();
  let lastError = null;
  while (Date.now() - started < timeoutMs) {
    try {
      const res = await fetch(url, {
        headers: token ? { "X-AgentCut-Token": token } : {},
      });
      if (res.ok) return await res.json();
      lastError = new Error(`health ${res.status}`);
    } catch (err) {
      lastError = err;
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
  throw new Error(`sidecar 健康检查超时：${lastError || url}`);
}

export class Sidecar {
  constructor({ python = "python", projectRoot, resourcesPath, backend,
                port, token, host = "127.0.0.1", webDir, location,
                logFile, onExit } = {}) {
    this.backend = backend || resolveBackend({
      projectRoot, resourcesPath,
      env: { ...process.env, AGENTCUT_PYTHON: python },
    });
    this.python = this.backend.command;
    this.projectRoot = projectRoot;
    this.port = port;
    this.token = token;
    this.host = host;
    this.webDir = webDir;
    this.location = location;
    this.logFile = logFile;
    this.onExit = onExit;
    this.proc = null;
    this.stopping = false;
    this.logStream = null;
  }

  get url() {
    return `http://${this.host}:${this.port}/`;
  }

  async start() {
    if (this.proc) return;
    if (this.logFile) {
      fs.mkdirSync(path.dirname(this.logFile), { recursive: true });
      this.logStream = fs.createWriteStream(this.logFile, { flags: "a" });
      this.logStream.write(`\n=== ${new Date().toISOString()} spawn ===\n`);
    }
    const args = buildServeArgs({
      host: this.host, port: this.port, token: this.token,
      webDir: this.webDir, location: this.location,
      prefix: this.backend.prefix,
    });
    this.proc = spawn(this.python, args, {
      cwd: this.backend.cwd || this.projectRoot,
      env: { ...process.env, PYTHONUNBUFFERED: "1",
             PYTHONIOENCODING: "utf-8" },
      windowsHide: true,
    });
    const pipe = (stream, label) => {
      if (!stream) return;
      stream.on("data", (chunk) => {
        const text = chunk.toString("utf8");
        this.logStream?.write(`[${label}] ${text}`);
        console.log(`[sidecar:${label}] ${text.trimEnd()}`);
      });
    };
    pipe(this.proc.stdout, "out");
    pipe(this.proc.stderr, "err");
    this.proc.on("exit", (code, signal) => {
      const expected = this.stopping;
      this.proc = null;
      this.logStream?.write(
        `=== exit code=${code} signal=${signal} expected=${expected} ===\n`);
      if (!expected) this.onExit?.(code, signal);
    });
    return this.proc;
  }

  async stop(timeoutMs = 5000) {
    if (!this.proc) return;
    this.stopping = true;
    const pid = this.proc.pid;
    this.logStream?.write(`=== stop pid=${pid} ===\n`);
    if (process.platform === "win32") {
      spawnSync("taskkill", ["/pid", String(pid), "/T", "/F"],
                { windowsHide: true });
    } else {
      this.proc.kill("SIGTERM");
    }
    await Promise.race([
      new Promise((resolve) => this.proc?.once("exit", resolve)),
      new Promise((resolve) => setTimeout(resolve, timeoutMs)),
    ]);
    if (this.proc) {
      try { this.proc.kill("SIGKILL"); } catch { /* ignore */ }
      this.proc = null;
    }
    this.logStream?.end();
    this.logStream = null;
    this.stopping = false;
  }
}

export async function smoke({ projectRoot, webDir, location, logFile,
                              python = "python", timeoutMs = 30000 } = {}) {
  const port = await findFreePort(8765);
  const token = `smoke-${Date.now()}`;
  const sidecar = new Sidecar({
    python, projectRoot, port, token, webDir, location, logFile,
  });
  await sidecar.start();
  try {
    const health = await waitForHealth({ port, token, timeoutMs });
    return { port, token, health };
  } finally {
    await sidecar.stop();
  }
}
