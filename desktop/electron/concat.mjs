/**
 * P4-4 Concat 首次下载与校验。
 *
 * 分发策略（AGPL-3.0）：安装包不内置 Concat 二进制，首次需要时按
 * `concat-manifest.json` 下载；校验 SHA256 通过后才解压/执行。
 *
 * manifest：
 * {
 *   "version": "0.2.12",
 *   "executable": "concat.exe",
 *   "files": [
 *     { "url": "https://.../concat-0.2.12-win64.zip",
 *       "sha256": "<64 hex>", "archive": "zip" }
 *   ]
 * }
 * url 也支持本地路径与 file://，便于离线包导入与测试。
 */

import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { execFile } from "node:child_process";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";
import { promisify } from "node:util";
import { fileURLToPath } from "node:url";

const execFileAsync = promisify(execFile);

export function sha256File(file) {
  return new Promise((resolve, reject) => {
    const hash = crypto.createHash("sha256");
    const stream = fs.createReadStream(file);
    stream.on("data", (chunk) => hash.update(chunk));
    stream.on("error", reject);
    stream.on("end", () => resolve(hash.digest("hex")));
  });
}

export function loadManifest(manifestPath) {
  const raw = fs.readFileSync(manifestPath, "utf-8");
  const doc = JSON.parse(raw);
  if (!doc || typeof doc !== "object") {
    throw new Error("concat-manifest.json 格式不正确");
  }
  return {
    version: String(doc.version || ""),
    executable: String(doc.executable || "concat.exe"),
    status: String(doc.status || ""),
    files: Array.isArray(doc.files) ? doc.files : [],
    mirrors: Array.isArray(doc.mirrors) ? doc.mirrors : [],
    offline: doc.offline && typeof doc.offline === "object" ? doc.offline : {},
    note: doc.note || "",
    manifestPath,
  };
}

/**
 * 汇总所有可用来源：files → mirrors → 同目录离线包。
 * 离线包不需要联网，适合内网/断网环境。
 */
function candidates(manifest) {
  const list = [...manifest.files, ...manifest.mirrors];
  if (!list.length) {
    const offline = manifest.offline || {};
    const archive = String(offline.archive || "");
    if (archive) {
      const local = path.resolve(path.dirname(manifest.manifestPath), archive);
      if (fs.existsSync(local)) {
        list.push({
          url: local,
          sha256: offline.sha256 || "",
          archive: offline.format || "zip",
          name: archive,
          offline: true,
        });
      }
    }
  }
  return list;
}

/**
 * 在目录中查找可执行文件（安装器可能装到子目录）。
 * 返回绝对路径，找不到返回空串。
 */
export function locateExecutable(dir, name) {
  const direct = path.join(dir, name);
  if (fs.existsSync(direct)) return direct;
  const stack = [dir];
  while (stack.length) {
    const current = stack.pop();
    let entries = [];
    try {
      entries = fs.readdirSync(current, { withFileTypes: true });
    } catch {
      continue;
    }
    for (const item of entries) {
      const full = path.join(current, item.name);
      if (item.isDirectory()) {
        stack.push(full);
      } else if (item.name.toLowerCase() === name.toLowerCase()) {
        return full;
      }
    }
  }
  return "";
}

function markerPath(targetDir) {
  return path.join(targetDir, ".installed.json");
}

export function concatStatus({ manifestPath, targetDir }) {
  const result = {
    installed: false,
    binary: "",
    version: "",
    manifest: manifestPath,
    error: "",
  };
  try {
    const manifest = loadManifest(manifestPath);
    result.version = manifest.version;
    result.binary = locateExecutable(targetDir, manifest.executable);
    result.installed = Boolean(result.binary);
    if (result.installed && fs.existsSync(markerPath(targetDir))) {
      const marker = JSON.parse(
        fs.readFileSync(markerPath(targetDir), "utf-8"));
      if (marker.version && marker.version !== manifest.version) {
        result.error = `已安装 ${marker.version}，清单为 ${manifest.version}`;
      }
    }
  } catch (err) {
    result.error = String(err.message || err);
  }
  return result;
}

async function copyLocal(source, dest, onProgress, label, totalHint) {
  const stat = fs.statSync(source);
  const total = Number(totalHint || stat.size || 0);
  await pipeline(fs.createReadStream(source), fs.createWriteStream(dest));
  onProgress?.({
    phase: "download", file: label, received: stat.size, total,
    progress: total ? Math.min(1, stat.size / total) : null,
  });
}

async function downloadHttp(url, dest, onProgress, label, totalHint) {
  const res = await fetch(url);
  if (!res.ok || !res.body) {
    throw new Error(`下载失败 ${res.status}：${url}`);
  }
  const total = Number(totalHint || res.headers.get("content-length") || 0);
  let received = 0;
  const source = Readable.fromWeb(res.body);
  source.on("data", (chunk) => {
    received += chunk.length;
    onProgress?.({
      phase: "download", file: label, received, total,
      progress: total ? Math.min(1, received / total) : null,
    });
  });
  await pipeline(source, fs.createWriteStream(dest));
}

async function fetchFile(url, dest, onProgress, label, totalHint,
                        manifestPath) {
  if (/^https?:/i.test(url)) {
    await downloadHttp(url, dest, onProgress, label, totalHint);
    return;
  }
  let local = url;
  if (url.startsWith("file://")) {
    local = fileURLToPath(url);
  } else if (!path.isAbsolute(url)) {
    local = path.resolve(path.dirname(manifestPath), url);
  }
  await copyLocal(local, dest, onProgress, label, totalHint);
}

async function extractZip(archive, targetDir) {
  const quote = (value) => String(value).replace(/'/g, "''");
  const command =
    `Expand-Archive -LiteralPath '${quote(archive)}' ` +
    `-DestinationPath '${quote(targetDir)}' -Force`;
  await execFileAsync("powershell.exe",
    ["-NoProfile", "-NonInteractive", "-Command", command],
    { windowsHide: true, timeout: 180000 });
}

/**
 * 以静默方式运行官方安装器（NSIS/MSI）。
 * NSIS 用 `/S /D=<目录>`；MSI 用 msiexec /qn /i ... INSTALLDIR=...
 * 安装器可能把程序装到子目录，安装后统一用 locateExecutable 查找。
 */
async function runInstaller(archive, targetDir, kind) {
  if (String(kind).toLowerCase() === "msi") {
    await execFileAsync("msiexec.exe",
      ["/qn", "/norestart", "/i", archive, `INSTALLDIR=${targetDir}`],
      { windowsHide: true, timeout: 600000 });
    return;
  }
  await execFileAsync(archive, ["/S", `/D=${targetDir}`],
    { windowsHide: true, timeout: 600000 });
}

/**
 * 确保 Concat 可用。返回 { ok, binary, version, installed, error }。
 * 校验失败不会留下可执行文件，也不会覆盖已安装版本。
 */
export async function ensureConcat({ manifestPath, targetDir, onProgress,
                                     env = process.env } = {}) {
  const manifest = loadManifest(manifestPath);
  fs.mkdirSync(targetDir, { recursive: true });
  const binary = path.join(targetDir, manifest.executable);

  const status = concatStatus({ manifestPath, targetDir });
  if (status.installed && !status.error) {
    onProgress?.({ phase: "done", progress: 1, message: "Concat 已安装" });
    return { ok: true, installed: true, binary: status.binary,
             version: manifest.version };
  }
  if (!manifest.files.length && !manifest.mirrors.length) {
    const offlineName = String((manifest.offline || {}).archive || "");
    const local = offlineName
      ? path.resolve(path.dirname(manifest.manifestPath), offlineName)
      : "";
    if (!local || !fs.existsSync(local)) {
      return {
        ok: false,
        installed: false,
        binary: "",
        version: manifest.version,
        error: "concat-manifest.json 未配置下载地址（status=" +
          `${manifest.status || "unset"}）；请填写 files/mirrors，` +
          `或把离线包 ${offlineName || "concat-<版本>-win64.zip"} 放到清单同目录，` +
          "或设置 AGENTCUT_CONCAT_URL_OVERRIDE",
      };
    }
  }
  if (env.AGENTCUT_CONCAT_URL_OVERRIDE) {
    manifest.files = [{
      url: env.AGENTCUT_CONCAT_URL_OVERRIDE,
      sha256: env.AGENTCUT_CONCAT_SHA256 || "",
      archive: env.AGENTCUT_CONCAT_ARCHIVE || "none",
    }];
  }

  let lastError = "";
  for (const item of candidates(manifest)) {
    const label = item.name || path.basename(String(item.url || "concat"));
    const temp = path.join(targetDir, `.${label}.download`);
    try {
      onProgress?.({ phase: "start", file: label, progress: 0 });
      await fetchFile(item.url, temp, onProgress, label, item.size,
                      manifestPath);
      if (!item.sha256 || !/^[a-f0-9]{64}$/i.test(item.sha256)) {
        throw new Error("清单缺少有效的 sha256");
      }
      const actual = await sha256File(temp);
      if (actual.toLowerCase() !== item.sha256.toLowerCase()) {
        throw new Error(`SHA256 不匹配（期望 ${item.sha256.slice(0, 8)}…，实际 ${actual.slice(0, 8)}…）`);
      }
      onProgress?.({ phase: "verify", progress: 0.95, message: "校验通过" });
      const kind = String(item.archive || "none").toLowerCase();
      if (kind === "zip") {
        await extractZip(temp, targetDir);
        fs.rmSync(temp, { force: true });
      } else if (kind === "installer" || kind === "msi") {
        // 官方安装器（setup.exe / msi）：静默安装到 targetDir 后查找可执行。
        onProgress?.({ phase: "install", progress: 0.97,
                       message: "正在安装 Concat" });
        await runInstaller(temp, targetDir, kind);
        try { fs.rmSync(temp, { force: true }); } catch { /* ignore */ }
      } else {
        // 单文件分发：统一落到清单声明的可执行文件名。
        fs.copyFileSync(temp, binary);
        fs.rmSync(temp, { force: true });
      }
      const found = locateExecutable(targetDir, manifest.executable);
      if (!found) {
        throw new Error(
          `安装后未在 ${targetDir} 找到 ${manifest.executable}；` +
          "可改用离线便携包（offline.archive）或手动指定目录");
      }
      fs.writeFileSync(markerPath(targetDir), JSON.stringify({
        version: manifest.version,
        sha256: item.sha256,
        installedAt: new Date().toISOString(),
        binary: found,
      }, null, 2));
      onProgress?.({ phase: "done", progress: 1, message: "Concat 就绪" });
      return { ok: true, installed: false, binary: found,
               version: manifest.version };
    } catch (err) {
      lastError = String(err.message || err);
      try { fs.rmSync(temp, { force: true }); } catch { /* ignore */ }
    }
  }
  onProgress?.({ phase: "error", progress: null, message: lastError });
  return {
    ok: false, installed: false, binary: "", version: manifest.version,
    error: lastError || "Concat 下载失败",
  };
}
