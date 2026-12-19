import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";

import { buildServeArgs, findFreePort, resolveBackend, waitForHealth }
  from "../electron/sidecar.mjs";

test("buildServeArgs 带上 token 与 webDir", () => {
  const args = buildServeArgs({
    port: 8765, token: "abc", webDir: "D:/web", location: "D:/out",
  });
  assert.deepEqual(args.slice(0, 6),
    ["-m", "agentcut", "serve", "--host", "127.0.0.1", "--port"]);
  assert.ok(args.includes("--token"));
  assert.ok(args.includes("abc"));
  assert.ok(args.includes("--web-dir"));
  assert.ok(args.includes("--location"));
});

test("resolveBackend 优先安装包 sidecar", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "agentcut-backend-"));
  const sidecarDir = path.join(root, "sidecar");
  fs.mkdirSync(sidecarDir);
  const exe = path.join(
    sidecarDir,
    process.platform === "win32" ? "agentcut-server.exe" : "agentcut-server",
  );
  fs.writeFileSync(exe, "stub");
  try {
    const backend = resolveBackend({
      projectRoot: root, resourcesPath: root, env: {},
    });
    assert.equal(backend.command, exe);
    assert.deepEqual(backend.prefix, []);
    assert.equal(backend.packaged, true);

    const dev = resolveBackend({ projectRoot: root, env: {} });
    assert.equal(dev.command, "python");
    assert.deepEqual(dev.prefix, ["-m", "agentcut"]);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("findFreePort 返回可绑定端口", async () => {
  const port = await findFreePort(8765);
  assert.ok(port >= 8765);
  await new Promise((resolve, reject) => {
    const server = http.createServer();
    server.once("error", reject);
    server.listen(port, "127.0.0.1", () => server.close(resolve));
  });
});

test("waitForHealth 拒绝错误 token 并接受正确 token", async () => {
  const server = http.createServer((req, res) => {
    if (req.headers["x-agentcut-token"] !== "good") {
      res.statusCode = 401;
      res.end("{}");
      return;
    }
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify({ name: "AgentCut", version: "test" }));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const port = server.address().port;
  try {
    await assert.rejects(
      waitForHealth({ port, token: "bad", timeoutMs: 600, intervalMs: 100 }),
      /健康检查超时/);
    const health = await waitForHealth({
      port, token: "good", timeoutMs: 2000, intervalMs: 100,
    });
    assert.equal(health.version, "test");
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});
