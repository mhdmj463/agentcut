# P5-5 CI 构建与发布 0.1.0

> 日期：2026-12-17
> 前置：P5-4 模型与 Concat 清单（`docs/p5-04-models-concat.md`）
> 回归：`python scripts/test_p5_ci.py`

## 1. 目标

打 tag 后无需本机即可拿到安装包：CI 跑回归与构建，Release 自动附上
安装包、SHA256 清单和发布说明（beta 状态、已知问题、性能基线、质量
结论、下一步）。退出条件：tag 后产出安装包与 release notes。

## 2. 交付物

| 文件 | 内容 |
|---|---|
| `.github/workflows/ci.yml` | push/PR：合规、README、模型清单、公开评测、IR v2、前端构建、桌面单测、其余回归（离线全量 22 个脚本） |
| `.github/workflows/release.yml` | tag `v*`：sidecar → 前端 → NSIS → SHA256SUMS → 发布说明 → 打包态 smoke → draft Release |
| `.gitignore` | 运行数据、构建产物、模型权重、密钥与日志不入库 |
| `scripts/release_notes.py` | 从仓库真实数据生成发布说明（阈值指纹、评测结论、安装包哈希） |
| `docs/releases/v0.1.0.md` | 首个版本的发布说明（含真实 SHA256） |
| `scripts/test_p5_ci.py` | 6 组回归校验工作流与说明 |

## 3. CI 设计

### 3.1 常规 CI（ci.yml）

- runner：`windows-latest`（项目只支持 Windows，sidecar/Electron 均在 Windows 验证）；
- 触发：`push` 到 main、`pull_request`、手动 `workflow_dispatch`；
- 并发组按 ref 取消旧任务，避免排队浪费；
- 步骤顺序：安装依赖（pip 缓存 + Node 24）→ 合规/编码/README/模型清单/
  公开评测/标注/检索/导出/IR v2 → `npm ci && npm run build` →
  `node --test tests` → 「其余回归（离线全量）」。

刻意**不**在常规 CI 跑 NSIS 安装/卸载（`test_p4_release.py`），因为需要
真实安装与卸载、耗时且对 runner 有副作用；这部分放在发布工作流与本地
验收中。

### 3.1.1 CI 覆盖范围

`scripts/test_*.py` 共 39 个，CI 分两类覆盖：

| 类别 | 脚本 | 说明 |
|---|---|---|
| 独立步骤 | `test_p5_compliance` / `test_cli_stdio` / `test_e4_shot_size` / `test_p5_readme` / `test_p5_models` / `test_p5_public_eval` / `test_p5_annotation` / `test_search_filters` / `test_export_segments` / `test_ir_v2` | 失败即中止，日志里一眼能看到是哪一项 |
| 批量步骤「其余回归（离线全量）」 | `scripts/run_ci_tests.py` 内的 22 个（corrections、desktop_project/shell、e2/e3、imitation×4、p2、p3×3、p4_home/jobs/packaging、p5_ci、p5_community、reference、timeline×2、v2_executor） | 逐个跑完再汇总失败名单，失败脚本各打印尾 15 行并写进 `::error::` 注解；本地可用 `python scripts/run_ci_tests.py test_e2.py` 单跑 |

批量步骤设 `AGENTCUT_SKIP_ELECTRON=1`：runner 无桌面会话，Electron
`--smoke` 由发布工作流用真实安装包验证，常规 CI 只做静态检查。

**刻意排除**（脚本本身有跳过分支，但跳过等于没测，不如写明原因）：

| 脚本 | 原因 | 本地已验证 |
|---|---|---|
| `test_e1.py` / `test_p0.py` / `test_p1_api.py` | 真实调用 Concat 引擎构图与导出，CI 未安装该引擎 | 是 |
| `test_e4.py` | 需要已索引的本地素材库（素材不入库），CI 会以「素材库为空」失败 | 是 |
| `test_p4_quality.py` | 需要 `.agentcut/eval/release/release-report.json`，属本地评测产物 | 是 |
| `test_p4_release.py` | 需要安装包 + 静默安装/卸载，对 runner 有副作用 | 否（安装退出码非 0） |
| `test_p4_models.py` | 需要模型缓存；无缓存时会走下载，耗时且依赖网络 | 是 |

`test_p1_api.py` 在本地暴露过一个真问题：素材库登记的路径经 junction
（本例 `C:\Users\moyu\.trae-cn` → `E:\AITools\.trae-cn`）解析后与登记
字符串不一致，预览接口 `/api/media/stream` 误判 403。已在
`allowed_media()` 里对「原始路径 + 解析路径」两套形态比对根目录与
`media` 表，未登记文件仍返回 403。


### 3.2 发布（release.yml）

| 顺序 | 步骤 | 失败即中止 |
|---|---|---|
| 1 | 安装 Python/Node 依赖 | ✅ |
| 2 | `python scripts/build_sidecar.py` | ✅ |
| 3 | `web`: `npm ci && npm run build` | ✅ |
| 4 | `desktop`: `electron-builder --win nsis --publish never` | ✅ |
| 5 | `Get-FileHash` 生成 `SHA256SUMS.txt` | ✅ |
| 6 | `release_notes.py --artifact <exe>` 生成说明 | ✅ |
| 7 | 打包目录 `AgentCut.exe --smoke` 退出码必须为 0 | ✅ |
| 8 | `softprops/action-gh-release@v2` 创建 **draft** Release | ✅ |

先 sidecar 后 NSIS：安装器通过 `extraResources` 收集 sidecar，顺序颠倒会
打出空壳包。Release 默认 `draft: true`，人工确认后再发布，避免半成品被
直接下载。

## 4. 发布说明脚本

```bash
python scripts/release_notes.py --version v0.1.0 \
  --artifact desktop/release/AgentCut-Setup-0.1.0.exe \
  --out docs/releases/v0.1.0.md
```

内容不是手写模板：

| 章节 | 数据来源 |
|---|---|
| 阈值版本/指纹 | `agentcut/eval/quality.py` 实时计算 |
| 公开评测结论 | `eval/public/report.json`（verdict + reasons） |
| 内部发布评测 | `.agentcut/eval/release/release-report.json`（存在时） |
| 安装包大小/SHA256 | `--artifact` 实际读取与哈希 |
| 已知问题/下一步 | 脚本内常量，随里程碑更新 |

## 5. 本次结果

| 项 | 值 |
|---|---|
| 版本 | desktop/web 均为 0.1.0 |
| 安装包 | `AgentCut-Setup-0.1.0.exe`（299,794,867 字节） |
| 发布说明 | `docs/releases/v0.1.0.md`，含真实 SHA256 |
| 质量结论 | 未通过（标注未满 + 基线 lowConfidenceRatio） |
| CI 状态 | 工作流已就绪，首次 push 后由 GitHub 执行 |

## 6. 遗留

- 工作流尚未在 GitHub 上真实跑过（本仓库未托管），合并后需观察首跑
  日志；`npm ci` 依赖 lockfile，若缺失会自动失败；
- 未做代码签名，Release 页面需保留 SmartScreen 说明；
- 未配置 `electron-updater` 自动更新，0.2 版本再评估；
- 打包态 smoke 只验证启动，未在 CI 内跑完整导出（需要 Concat 下载）。

## 7. 使用

```bash
# 本地生成发布说明
python scripts/release_notes.py --version v0.1.0 --artifact <exe路径>

# 发布
git tag v0.1.0 && git push origin v0.1.0
# → CI 构建 → draft Release → 人工确认后发布
```
