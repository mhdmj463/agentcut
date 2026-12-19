import test from "node:test";
import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { concatStatus, ensureConcat, locateExecutable }
  from "../electron/concat.mjs";

function sha256(file) {
  return crypto.createHash("sha256")
    .update(fs.readFileSync(file)).digest("hex");
}

function setup() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "agentcut-concat-"));
  const payload = path.join(root, "concat-payload.exe");
  fs.writeFileSync(payload, "fake-concat-binary");
  return { root, payload, target: path.join(root, "target") };
}

function writeManifest(root, payload, overrides = {}) {
  const manifest = {
    version: "0.2.12",
    executable: "concat.exe",
    files: [{
      url: payload,
      sha256: sha256(payload),
      archive: "none",
      ...overrides,
    }],
  };
  const file = path.join(root, "concat-manifest.json");
  fs.writeFileSync(file, JSON.stringify(manifest, null, 2));
  return file;
}

test("ensureConcat 校验后安装并写入标记", async () => {
  const { root, payload, target } = setup();
  const manifestPath = writeManifest(root, payload);
  const progress = [];
  try {
    const result = await ensureConcat({
      manifestPath, targetDir: target, onProgress: (p) => progress.push(p),
    });
    assert.equal(result.ok, true);
    assert.equal(fs.existsSync(result.binary), true);
    assert.equal(fs.readFileSync(result.binary, "utf-8"), "fake-concat-binary");
    assert.ok(fs.existsSync(path.join(target, ".installed.json")));
    assert.ok(progress.some((p) => p.phase === "done"));

    const again = await ensureConcat({ manifestPath, targetDir: target });
    assert.equal(again.ok, true);
    assert.equal(again.installed, true);

    const status = concatStatus({ manifestPath, targetDir: target });
    assert.equal(status.installed, true);
    assert.equal(status.version, "0.2.12");
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("SHA256 不匹配不留下可执行文件", async () => {
  const { root, payload, target } = setup();
  const manifestPath = writeManifest(root, payload, {
    sha256: "0".repeat(64),
  });
  try {
    const result = await ensureConcat({ manifestPath, targetDir: target });
    assert.equal(result.ok, false);
    assert.match(result.error, /SHA256/);
    assert.equal(fs.existsSync(path.join(target, "concat.exe")), false);
    assert.equal(fs.existsSync(path.join(target, ".installed.json")), false);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("清单为空时给出明确提示", async () => {
  const { root, target } = setup();
  const manifestPath = path.join(root, "empty.json");
  fs.writeFileSync(manifestPath, JSON.stringify({
    version: "0.2.12", executable: "concat.exe", files: [],
  }));
  try {
    const result = await ensureConcat({ manifestPath, targetDir: target });
    assert.equal(result.ok, false);
    assert.match(result.error, /未配置下载地址/);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("无下载地址时可用同目录离线包", async () => {
  const { root, payload, target } = setup();
  const offline = path.join(root, "concat-0.2.12-win64.bin");
  fs.copyFileSync(payload, offline);
  const manifestPath = path.join(root, "concat-manifest.json");
  fs.writeFileSync(manifestPath, JSON.stringify({
    version: "0.2.12",
    executable: "concat.exe",
    status: "unset",
    files: [],
    mirrors: [],
    offline: {
      archive: "concat-0.2.12-win64.bin",
      format: "none",
      sha256: sha256(offline),
    },
  }));
  try {
    const result = await ensureConcat({ manifestPath, targetDir: target });
    assert.equal(result.ok, true);
    assert.equal(fs.readFileSync(result.binary, "utf-8"), "fake-concat-binary");
    const marker = JSON.parse(
      fs.readFileSync(path.join(target, ".installed.json"), "utf-8"));
    assert.equal(marker.version, "0.2.12");
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("locateExecutable 能定位子目录里的可执行文件", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "agentcut-locate-"));
  try {
    const nested = path.join(root, "Concat", "bin");
    fs.mkdirSync(nested, { recursive: true });
    fs.writeFileSync(path.join(nested, "concat.exe"), "bin");
    assert.equal(locateExecutable(root, "concat.exe"),
                 path.join(nested, "concat.exe"));
    assert.equal(locateExecutable(root, "missing.exe"), "");
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("installer 类型校验通过但安装失败时报错且不留可执行", async () => {
  const { root, payload, target } = setup();
  const manifestPath = writeManifest(root, payload, { archive: "installer" });
  try {
    const result = await ensureConcat({ manifestPath, targetDir: target });
    // payload 不是真实安装器，静默安装必然失败：必须明确报错，不能把
    // 待安装文件直接当可执行文件留下。
    assert.equal(result.ok, false);
    assert.ok(result.error.length > 0);
    assert.equal(fs.existsSync(path.join(target, "concat.exe")), false);
    assert.equal(fs.existsSync(path.join(target, ".installed.json")), false);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
