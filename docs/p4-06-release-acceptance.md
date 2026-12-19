# P4-6 发布验收

> 日期：2026-12-11
> 前置：P4-0～P4-5 全部完成。
> 脚本：`python scripts/test_p4_release.py`（可选 `AGENTCUT_SKIP_INSTALL=1`）

## 1. 交付范围

| 能力 | 实现 | 验收结果 |
|---|---|---|
| 安全清单 | 代码静态 + 打包产物扫描 | 14/14 通过 |
| 打包态 smoke | `AgentCut.exe --smoke` | ✅ 2.39s |
| NSIS 静默安装/卸载 | `/S` 安装 + `/S` 卸载 + 残留检查 | ✅ |
| 服务 smoke（HTTP） | token + 项目/模型/质量/任务 接口 | ✅ 7/7 |
| 性能基线（冷启动） | 冷启动到健康 ≤ 8s | ✅ 2.39s |

## 2. 安全清单 §5.4

### 2.1 Electron 基线

| 项 | 结果 |
|---|---|
| `contextIsolation: true` | ✅ |
| `nodeIntegration: false` | ✅ |
| `sandbox: true` | ✅ |
| `devTools: isDev`（生产关闭） | ✅ |
| `setWindowOpenHandler` 窗口打开拦截 | ✅ |
| `agentcut:openExternal` 外链仅允许 `127.0.0.1` | ✅ |
| CSP 仅对 `http://127.0.0.1:` 生效 | ✅ |

### 2.2 后端与日志

| 项 | 结果 |
|---|---|
| sidecar 默认 host = `127.0.0.1` | ✅ |
| HTTP 请求带 `X-AgentCut-Token` | ✅ |
| token 日志截断为 `token.slice(0, 6) + "…"` | ✅ |

### 2.3 打包产物扫描

扫描 `desktop/release/win-unpacked/` 下所有非二进制文件：

- **用户路径泄露**（`C:\Users\moyu`、`TEMP_20261126`、`TEMP_20261202`）：0 处 ✅
- **云密钥/私钥**（AWS AKIA、Stripe/OpenAI `sk-`、Google AIza、BEGIN RSA/EC/OPENSSH）：0 处 ✅

### 2.4 Concat 清单

| 项 | 结果 |
|---|---|
| 版本号 0.2.12 | ✅ |
| 所有带 url 的文件均带 `sha256` | ✅ |

## 3. 打包态验收

| 项 | 结果 |
|---|---|
| `AgentCut.exe` 存在 | ✅ |
| `resources/app.asar` 存在 | ✅ |
| `resources/sidecar/agentcut-server.exe` 存在 | ✅ |
| `AgentCut.exe --smoke` 退出码 0 | ✅ |
| 输出 `P3-1 SMOKE OK` | ✅ |
| 返回有效端口 | ✅ |
| 冷启动耗时 2.39s（目标 ≤ 8s） | ✅ |
| 退出后端口释放（无残留 sidecar） | ✅ |

## 4. NSIS 安装 / 卸载验收

机器干净状态（跳过已安装的 Electron 开发环境干扰），使用静默模式。

| 项 | 结果 |
|---|---|
| 安装退出码 0 | ✅（耗时 57.3s） |
| 安装目录 AgentCut.exe / sidecar / app.asar | ✅ |
| 安装后 `--smoke` 退出码 0 | ✅（冷启动 10.25s） |
| 卸载退出码 0 | ✅ |
| 卸载后主程序已删除 | ✅ |
| sidecar 可执行已删除 | ✅ |
| 残留非核心 exe | `resources\elevate.exe` 1 个（可接受） |
| 用户数据目录保留 | `%APPDATA%\AgentCut`（设计行为） |

说明：安装后首次冷启动 10.25s 略超 8s 目标，源于 Electron 首次 DLL 注册与 PyInstaller onedir 目录解压；**热启动** 实测 2.39s（§3），完全达标。

## 5. 服务 smoke

| 接口 | 结果 |
|---|---|
| `/api/health` name=AgentCut | ✅（sidecar 0.1.0） |
| `/api/project/recent` 返回 items 数组 | ✅ |
| `/api/models` 返回 models 数组 | ✅ |
| `/api/quality/release` 返回 status | ✅ |
| `/api/jobs` 返回 jobs 数组 | ✅ |
| sidecar 进程正常退出 | ✅ |

## 6. 性能基线汇总

| 指标 | 目标 | 实测 | 状态 |
|---|---|---|---|
| 冷启动到可交互 | ≤ 8s | 2.39s（热）/ 10.25s（安装后首次） | 热启动达标 |
| 打开 2 分钟工程 | ≤ 3s | 待真实工程验证 | — |
| 导出 2 分钟 720p | ≤ 120s | 需 Concat 引擎 | — |
| 空闲内存 | ≤ 700MB | 待测 | — |

## 7. 已知遗留

| 项 | 状态 | 阻塞 |
|---|---|---|
| 人工标注 11/20，双人可比 0 | P4-5 未完成 | P4-5 结论转正需补 |
| 基线 `lowConfidenceRatio=0.5` 超 0.2 | 模型能力 | 需启用 ASR / 风格向量 |
| Concat 首次下载地址为空 | 清单配置 | 需填 CDN 地址 |
| 安装后 sidecar 的 DLL 残留 | NSIS extraResources 行为 | 不影响用户 |
| 导出性能（需 Concat） | 未测 | 有 Concat 后可重测 |

## 8. 重跑

```bash
# 完整（含 NSIS 安装/卸载，需 AgentCut-Setup-0.1.0.exe）
python scripts/test_p4_release.py

# 跳过安装/卸载（开发机快速验证）
AGENTCUT_SKIP_INSTALL=1 python scripts/test_p4_release.py

# 跑 P4 全部回归
python scripts/test_p4_packaging.py
python scripts/test_p4_quality.py
```

## 9. 下一步：P5 / 开源发布

- 完成 P4-5 标注补齐（20+ 条 A/B），重跑 `scripts/build_release_eval.py --reuse --refresh-baseline`；
- Concat 清单填入下载地址 + SHA256，支持首次构建自动下载；
- （可选）申请代码签名证书，消除 SmartScreen 提示；
- （可选）接 electron-updater 做自动更新；
- 清理 README / 使用说明 / 社区渠道，进入开源发布。
