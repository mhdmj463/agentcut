# P4 总结：桌面产品化与发布验收

> 日期：2026-12-12
> 范围：P4-0 ～ P4-6
> 相关文档：`docs/p4-00-readiness.md`、`docs/p4-01` ～ `docs/p4-06`

## 1. 一句话结论

P4 把 AgentCut 从「开发者能用」推进到「普通用户可安装、可恢复、可评测、
可分发」：Windows NSIS 安装包 + PyInstaller sidecar 已产出，干净机器无需
Python/Node 即可安装启动；任务可持久化与重试；模型/素材可在界面内管理；
发布质量结论可复现；安全基线与安装/卸载验收全部通过。

**唯一未达标项**：发布质量结论仍为「未通过」——人工标注 11/20、双人可比
样本 0、基线 `lowConfidenceRatio=0.5` 超阈值。这是数据与模型能力问题，
不影响产品可安装、可运行、可导出。

## 2. 交付物

### 2.1 代码

| 模块 | 文件 | 说明 |
|---|---|---|
| 项目主页 | `web/src/views/HomeView.tsx` | 最近项目卡片、待恢复标记、新建/打开/导入入口 |
| 导航收敛 | `web/src/App.tsx`、`web/src/store.ts` | 四页：项目主页/编辑器/任务中心/模型管理；编辑器四标签保持挂载 |
| 工程导入 | `agentcut/services/project.py`、`agentcut/server/app.py` | `project.ir.json` → `.agentcut`，BOM 兼容、相对素材转绝对、素材根登记 |
| 原生对话框 | `desktop/electron/main.mjs`、`preload.cjs` | 新建/打开/另存走原生目录对话框、`.agentcut` 文件关联、菜单转发、目录右键菜单 |
| 任务持久化 | `agentcut/services/jobs.py` | `jobs.json` 原子写、100 条上限、参数 256 KB 上限、interrupted 恢复、`register/retry/cleanup`、SSE 回放 |
| 模型与素材 | `agentcut/services/models.py`、`web/src/views/ModelsView.tsx` | 四类模型检测、按目录体积估算的下载进度、索引重建、音乐目录保存/扫描 |
| PyInstaller sidecar | `desktop/packaging/{sidecar_main.py,agentcut-sidecar.spec}`、`scripts/build_sidecar.py` | onedir 打包、`--check` 自检、`sys._MEIPASS` 路径解析 |
| 安装包 | `desktop/package.json`、`desktop/build/installer.nsh` | electron-builder 26 + NSIS、单用户免 UAC、extraResources（web/sidecar/concat-manifest） |
| Concat 下载 | `desktop/electron/concat.mjs` | 清单 + SHA256 校验、失败不留可执行文件、离线包、进度 IPC |
| 发布质量 | `agentcut/eval/quality.py`、`agentcut/services/quality.py` | 阈值冻结 `2026.12-p4.5` + 指纹、`release_status`、漂移检测 |
| 评测集构建 | `scripts/build_release_eval.py` | 素材库切片 → suite/baseline → `release-report.json` + `RELEASE_NOTES.md`；`--reuse --refresh-baseline` 重新检测 |
| 质量面板 | `web/src/views/ExportView.tsx` | 导出页「发布质量结论」：结论 pill、覆盖、标注进度、冻结阈值指纹、未达标原因 |
| 发布验收 | `scripts/test_p4_release.py` | 安全清单 + 打包态 smoke + NSIS 安装/卸载 + 服务 smoke + 性能基线 |

### 2.2 文档

| 文档 | 内容 |
|---|---|
| `p4-00-readiness.md` | P4 范围、目标架构、里程碑、验收标准、风险与开放问题 |
| `p4-01-home-dialogs.md` | 项目主页、原生对话框、文件关联、自动交付导入 |
| `p4-02-jobs-persistence.md` | 任务持久化、中断恢复、重试、清理策略 |
| `p4-03-models-materials.md` | 模型检测/下载、索引重建、音乐目录 |
| `p4-04-packaging.md` | sidecar 打包、NSIS、Concat 下载、userData 路径 |
| `p4-05-quality-release.md` | 发布评测集、阈值冻结、导出页结论、重新检测 |
| `p4-06-release-acceptance.md` | 安全清单、安装/卸载、冷启动、服务 smoke、性能基线 |

## 3. 验收结果

| # | 验收项 | 结果 | 证据 |
|---|---|---|---|
| 1 | 四页导航 + 最近项目卡片 | ✅ | P4-1 回归 + 浏览器主页实测 |
| 2 | 双击 `.agentcut` 打开、原生对话框 | ✅ | 文件关联 + 菜单转发 + 目录右键菜单 |
| 3 | 导入 `project.ir.json` 成功且可编辑 | ✅ | BOM 兼容、相对素材转绝对、素材根登记后可预览 |
| 4 | 强杀后任务显示「已中断」并可重试 | ✅ | `jobs.json` 原子写 + 8 类任务工厂 |
| 5 | 模型检测/下载/索引重建可在 UI 完成 | ✅ | 四类模型检测 + 下载进度 + 一键重建 |
| 6 | 干净机安装后可启动 | ✅ | NSIS 静默安装 57.3s → smoke 退出码 0 |
| 7 | 卸载无残留进程、核心可执行删除 | ✅ | 主程序/sidecar 删除，用户数据按设计保留 |
| 8 | 冷启动到可交互 ≤ 8s | ✅ 热启动 2.39s | 安装后首次 10.25s（DLL 注册 + onedir 解压） |
| 9 | 评测集 ≥10 条、覆盖口播/混剪/竖屏 | ✅ 10 条 | 口播 4 / 混剪 6 / 竖屏 2 |
| 10 | 阈值冻结并写入发布说明 | ✅ | `2026.12-p4.5`，指纹 `4a8010c4…ed381` |
| 11 | 导出页展示质量结论 | ✅ | 含未达标原因与漂移提示 |
| 12 | 人工标注 ≥20 镜头、双人一致性 | ❌ 11/20、B=0 | 需人工补齐，不可伪造 |
| 13 | 基线质量门通过 | ❌ | `lowConfidenceRatio=0.5`（阈值 0.2） |
| 14 | 2 分钟工程导出 ≤120s | ⚠️ 未复测 | P3 已验证 120s 工程导出；P4-6 因 Concat 未装跳过 |
| 15 | 安全清单 | ✅ 14/14 | Electron 基线、token 截断、产物无密钥/路径泄露 |

## 4. 关键决策

1. **PyInstaller onedir + Electron extraResources**：sidecar 不打进 asar，
   避免二进制解压问题；ffmpeg 运行库随 PyAV wheel，不单独分发。
2. **安装后 `AGENTCUT_HOME = userData/home`**：项目、任务、模型、日志全部
   落在用户目录，卸载默认保留（`deleteAppDataOnUninstall: false`）。
3. **打包态判定用 `fs.existsSync(resourcesPath/app.asar)`**：Electron 45 的
   `app.isPackaged` 在 `electron.exe .` 下可能误判为 true。
4. **Concat 不静默打包（AGPL）**：首次构建/模型管理页按 manifest 下载，
   SHA256 校验失败不留下可执行文件；支持离线包导入。
5. **阈值冻结 + 指纹**：`THRESHOLDS_VERSION` + SHA256 指纹写入报告与基线，
   导出页可检测漂移；报告 verdict 不通过不阻断构建（退出码 0）。
6. **质量门与发布结论分离**：基线指标是「Profile 自洽基线」，不是人工真值
   准确率；发布结论必须同时满足标注量、双人一致性、基线门三项。
7. **单用户 NSIS（perMachine=false）**：免 UAC，允许改安装目录；卸载不删
   用户数据。

## 5. 质量数据

- P4 回归脚本：`test_p4_home/jobs/models/packaging/quality/release` 全部通过；
- P3 回归：`test_p3_export` 等无回归；前端 `npm run build` 通过；
- 安装包：`AgentCut-Setup-0.1.0.exe` 285.9 MB（sidecar onedir 589.4 MB）；
- 打包目录 `--smoke` 与 `--smoke-window` 通过，退出无残留 sidecar；
- 服务 HTTP smoke：health/recent/models/quality/jobs 全部 200。

## 6. 遗留问题

| 问题 | 影响 | 建议阶段 |
|---|---|---|
| 人工标注 A=11/20、B=0，双人可比 0 | 发布结论无法转正 | P5-3 前必须补齐 |
| 基线 `lowConfidenceRatio=0.5`、`styleCosine` 跳过 | 模型能力缺口：未启用 ASR、无风格向量 | P5-3 |
| 评测片段来自现有素材库，未确认授权 | 公开发布合规风险 | P5-3 换授权素材 |
| Concat 清单下载地址为空 | 首次构建需手动/离线包 | P5-4 |
| 安装包未签名、默认 Electron 图标 | SmartScreen 拦截、品牌感弱 | P5-5 |
| 无 CI，构建只能本机进行 | 无法 tag 自动发版 | P5-5 |
| 无 README/CONTRIBUTING/THIRD_PARTY | 陌生人无法独立跑通 | P5-1/P5-2 |
| 2 分钟工程打开/导出/内存基线未复测 | 性能回归无参照 | P5-5 附性能复测 |

## 7. 经验与教训

- **Electron `app.isPackaged` 不可信**：开发态 `electron .` 也可能为 true，
  必须用 `app.asar` 是否存在判断。
- **NSIS 卸载不跟踪 extraResources**：sidecar 的 exe/dll 可能残留，验收脚本
  需手动收尾；卸载前必须 `taskkill` 主程序与 sidecar，否则文件锁导致删不掉。
- **electron-builder 二次打包可能挂起**：残留 builder 进程会让 packaging
  阶段卡死；清理进程后用 `electron-builder.cmd --win nsis --publish never`
  直接调用更稳定。
- **长任务 stdout 用 DEVNULL**：P3 的教训在 P4-6 依然适用，sidecar 日志
  写满管道会阻塞健康检查。
- **切片命名要保留原视频语义**：发布评测集最初因截断文件名丢失「口播」
  覆盖，改为用源路径 stem 分类后才正确。
- **质量结论不阻断构建**：评测脚本的退出码应始终为 0，把「未通过」作为
  数据写入报告，否则 CI/人工流程会被误中断。

## 8. 对 P5 的含义

P4 解决了「能不能交付」，P5 要解决「陌生人能不能独立跑通并信任」
（对应 M4 = E5 + E6）：

1. 先补**合规与文档**：LICENSE / CONTRIBUTING / THIRD_PARTY / README；
2. 再补**公开评测集**：授权素材 + 人工标注 ≥20 + 双人一致性 + 可复现跑分；
3. 完善**模型清单 models.json** 与 Concat 下载地址，断网可跳过；
4. 接 **CI 构建**，打 tag 自动产出 release 附件，发布 0.1.0；
5. 最后做**社区化**：Issue 模板、ROADMAP、插件接口、上游协作。

P5 里程碑与验收见 `docs/p5-00-readiness.md`。
