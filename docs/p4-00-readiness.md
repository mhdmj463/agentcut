# P4 就绪报告：从可用到可交付

> 日期：2026-12-10
> 前置：P3 已完成，总结见 `docs/p3-summary.md`。
> 目标：把 AgentCut 从「开发者能用」推进到「普通用户可安装、可恢复、
> 可评测、可分发」。

## 1. P4 主题

一句话：**桌面产品化与发布验收**。

P3 已跑通「打开项目 → 编辑 → 自动保存 → 崩溃恢复 → 导出 MP4」；
P4 要补齐项目主页、任务可靠性、模型获取、安装包与质量/性能基线，
让干净 Windows 机器无需 Python/Node 即可完成同样的链路。

## 2. 范围

### 2.1 必须做

1. 项目主页与导航收敛（项目主页/编辑器/任务中心/模型管理）；
2. 原生目录对话框、最近项目、文件关联（双击 `.agentcut` 打开）；
3. 导入 P2/P3 自动交付的 Concat 工程（`project.ir.json` → IR v2）；
4. 任务持久化、进度恢复、失败重试、过期清理；
5. 模型检测/下载（ASR、视觉模型）与索引重建；
6. Python sidecar 打包、Concat 首次下载、NSIS 安装包；
7. 真实评测集 10～30 条、人工标注 ≥20 镜头、阈值冻结；
8. 性能基线与发布验收（安装/升级/卸载/安全）。

### 2.2 明确不做

- 不做云端账号/协作/上传；
- 不做 macOS/Linux 安装包（保留接口，P5 再评估）；
- 不做完整专业 NLE（转场、关键帧曲线、多机位）；
- 不做生成式 B-roll/数字人；
- 不静默打包 Concat（AGPL，沿用首次下载）。

## 3. 目标架构

```
AgentCut-Setup.exe (NSIS, electron-builder)
└─ resources/
   ├─ app.asar              # Electron 主进程 + web/dist
   ├─ sidecar/              # PyInstaller onedir（Python 3.11）
   │  ├─ agentcut.exe
   │  ├─ ffmpeg/ffprobe     # 或 PyAV 自带库
   │  └─ _internal/
   └─ concat-manifest.json  # 版本/校验和/下载地址（不打包二进制）
用户目录（userData / 素材库 home）
├─ recent-projects.json
├─ jobs.json                # P4-2 任务快照
├─ models/                  # whisper / 视觉模型
├─ logs/
└─ projects/                # 默认项目位置
```

启动顺序：Electron → 解压/校验 sidecar（安装时已就位）→ 查找空闲端口 →
spawn `agentcut serve` → token + 健康检查 → 加载窗口；Concat 在首次构建
或「模型管理」中按 manifest 下载并校验 SHA256。

## 4. 里程碑

| 里程碑 | 内容 | 退出条件 |
|---|---|---|
| P4-0 总结与就绪 | P3 总结、P4 范围/架构/验收 | 本文 + `docs/p3-summary.md` |
| P4-1 项目主页与原生对话框 ✅ | 四页导航、最近项目卡片、新建/打开/另存用原生对话框、文件关联、自动交付导入；实施见 `docs/p4-01-home-dialogs.md` | 双击 `.agentcut` 能打开；最近项目可重链；导入 `project.ir.json` 成功 |
| P4-2 任务持久化与重试 ✅ | `jobs.json`、任务描述符、重启恢复、失败重试、清理策略；实施见 `docs/p4-02-jobs-persistence.md` | 构建中强杀 → 重启显示中断任务 → 重试成功 |
| P4-3 模型与素材管理 ✅ | 模型检测/下载进度、索引重建按钮、音乐目录设置；实施见 `docs/p4-03-models-materials.md` | 缺模型时有引导并完成下载；UI 可重建索引 |
| P4-4 打包与分发 ✅ | PyInstaller sidecar、ffmpeg、NSIS、Concat 下载、版本与日志；实施见 `docs/p4-04-packaging.md` | 干净 Win11 安装后可启动并导出 10s 片（安装验收在 P4-6） |
| P4-5 质量闭环 ✅ | 10～30 条评测集、人工标注 ≥20 镜头、阈值冻结、导出质量提示；实施见 `docs/p4-05-quality-release.md`（标注 11/20 未达标） | 评测报告可复现；阈值写入发布说明 |
| P4-6 发布验收 ✅ | 安装/升级/卸载、2 分钟 E2E、安全、性能、文档；实施见 `docs/p4-06-release-acceptance.md` | 下文 §5 全部通过 |

## 5. 验收标准

### 5.1 功能

1. 干净 Win10/11 x64（无 Python/Node）安装后启动到可交互 ≤ 8s；
2. 项目主页可新建/打开/最近项目；双击 `.agentcut` 直接打开；
3. 导入自动交付工程后时间线可编辑、可导出；
4. 构建中强杀应用，重启后任务列表显示「已中断」，可一键重试；
5. 缺 ASR/视觉模型时提示下载，下载进度可见，完成后可重建索引；
6. 2 分钟工程：打开 ≤3s、导出 ≤120s、导出后可播放；
7. 崩溃恢复对话框可选恢复并另存，原项目不被覆盖；
8. 卸载后无残留进程/服务，用户项目与模型目录按提示保留。

### 5.2 质量

1. 评测集 ≥10 条参考片，覆盖口播/混剪/竖屏；
2. 人工标注 ≥20 镜头、双人一致性报告可生成；
3. 质量门阈值冻结并写入发布说明；
4. 导出页展示最近一次评测/质量结论（或明确「未评测」）。

### 5.3 性能基线（参考机：Ultra 7 255HX / 15.4GB）

| 指标 | 目标 |
|---|---|
| 冷启动到可交互 | ≤ 8s |
| 打开 2 分钟工程 | ≤ 3s |
| 生成 480p 代理（2 分钟） | ≤ 60s |
| 导出 2 分钟 720p | ≤ 120s |
| 空闲内存 | ≤ 700MB |
| 时间线拖动帧率 | ≥ 30fps（100 片段） |

### 5.4 安全

沿用 P3 清单：仅 `127.0.0.1` + token、Electron 基线、preload 白名单、
路径穿越拒绝、外链白名单、token 不入日志；新增：

- 安装包不包含明文密钥/用户路径；
- Concat 下载校验 SHA256，失败不执行；
- 更新包校验签名/哈希（无证书时至少哈希 + HTTPS）。

## 6. 依赖与前置

| 依赖 | 状态 | 说明 |
|---|---|---|
| P3 项目包/编辑/导出 | 完成 | 直接复用 |
| Concat 0.2.12 | 已安装 | 需固定版本与下载清单 |
| PyInstaller / electron-builder | 未引入 | P4-4 新增 |
| 评测集与人工标注 | 0/10、0/20 | P4-5 补齐，见 `docs/p2-summary.md` |
| 视觉/风格向量 | 空 | P4-5 评估是否保留 |
| 代码签名证书 | 无 | 需确认是否采购 |

## 7. 风险

| 风险 | 等级 | 缓解 |
|---|---|---|
| PyInstaller 打包后 Concat 子进程/路径失效 | 高 | 用 `sys._MEIPASS`/相对 sidecar 目录解析；干净机验证 |
| 无签名安装包被 SmartScreen 拦截 | 高 | 申请证书；否则文档说明「更多信息→仍要运行」 |
| Concat 首次下载失败（网络/地域） | 高 | 多镜像、断点续传、校验失败可重试、离线包导入 |
| 模型体积大导致安装包过大 | 中 | 模型不内置，首次下载到 userData |
| 任务持久化与线程状态不一致 | 中 | 只持久化描述符+终态；重启未完成标记 interrupted |
| 文件关联劫持/多实例 | 中 | `second-instance` 转发路径；只注册 `.agentcut` |
| 评测集版权 | 中 | 只用自有/授权素材，记录来源与许可 |
| 自动保存与打包路径权限 | 中 | userData 默认目录，项目路径失败时提示另存 |

## 8. 开放问题（P4-0 确认）

1. 安装包形态：NSIS 单用户 vs 全用户？建议单用户（免 UAC），后续再做 MSI。
2. Python 打包：PyInstaller onedir（推荐，启动快）还是 Nuitka？
3. ffmpeg 来源：系统 ffmpeg、PyAV 自带库，还是随包附带静态构建？
4. Concat 分发：首次启动下载还是安装时下载？建议首次构建前下载，
   带 SHA256 与版本锁定。
5. 文件关联：是否默认关联 `.agentcut`？需要卸载时清理注册表。
6. 任务持久化位置：`userData/jobs.json`（推荐，跨项目）还是项目包内？
7. 更新通道：先手工下载安装包，还是接 electron-updater？
8. 评测集素材来源与许可，人工标注人力安排。

## 9. 建议顺序

P4-0 → P4-1（主页/对话框）→ P4-2（任务持久化）→ P4-3（模型管理）
→ P4-4（打包）→ P4-5（质量）→ P4-6（发布验收）。

P4-4 可与 P4-5 并行：打包在开发机推进，评测集在素材/标注侧推进。

## 10. 交接清单

- 读：`docs/p3-summary.md`、`docs/p3-07-recovery-acceptance.md`、
  `docs/p4-01-home-dialogs.md`、`docs/p4-02-jobs-persistence.md`、
  `docs/p4-03-models-materials.md`、`docs/p4-04-packaging.md`、
  `docs/p4-05-quality-release.md`；
- 跑：`python scripts/test_p4_home.py`、`python scripts/test_p4_jobs.py`、
  `python scripts/test_p4_models.py`、`python scripts/test_p4_packaging.py`、
  `python scripts/test_p4_quality.py`、`python scripts/test_p3_recovery.py`、
  `python scripts/test_p3_e2e_export.py`
  （后者需真实素材与 GPU/Concat）；
- 构建：`cd web && npm run build`；桌面壳：`cd desktop && npm start`；
- 关键约束：IR v2 唯一合同、`.agentcut` 目录包、Concat AGPL 首次下载、
  不复制参考画面/音频、不做生成式视频。
