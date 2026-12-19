# P5 就绪报告：开源发布与社区化

> 日期：2026-12-12
> 前置：P4 已完成，总结见 `docs/p4-summary.md`。
> 目标：把 AgentCut 从「可交付的桌面程序」推进到「陌生人能独立跑通、
> 分数可复现、社区可参与」的开源项目（对应 M4 = E5 + E6）。

## 1. P5 主题

一句话：**开源发布（E5）+ 社区化（E6）**。

P4 已有 Windows 安装包、任务持久化、模型管理与发布质量报告，但项目
仍缺少开源四件套（LICENSE/README/贡献指南/第三方许可）、公开可复现的
评测分数、CI 自动构建与社区协作入口。P5 不改主链路功能，重点是把
「能跑」变成「别人也能跑、敢用、愿意贡献」。

## 2. 范围

### 2.1 必须做

1. 许可证与合规：`LICENSE`（AGPL-3.0）、`CONTRIBUTING.md`、
   `THIRD_PARTY.md`（含每个模型的来源/许可证/是否可商用）；
2. README 与 10 分钟跑通示例：能做什么/不能做什么、架构图、安装与
   首次出片路径、常见问题；
3. 公开评测集与跑分脚本：授权素材、匿名化、人工标注 ≥20 且双人一致性、
   一键复现同一分数；
4. 模型清单 `models.json`：名称/来源/大小/SHA256/许可证，首次启动引导
   下载、断网可跳过；Concat 清单填入真实下载地址；
5. CI 构建（Windows 先行）：打 tag 自动产出 release 附件；
6. 发布 0.1.0：beta 状态、已知问题、下一步路线写进 release notes；
7. 社区入口：Issue 模板（bug/feature/使用问题）、`ROADMAP.md`
   （正在做/计划/明确不做）。

### 2.2 明确不做

- 不做云端账号/协作/上传；
- 不做 macOS/Linux 安装包（CI 保留矩阵接口，后续再开）；
- 不做完整专业 NLE、生成式 B-roll/数字人；
- 插件 SDK（E6-1）只做最小接口与一个示例，不做完整插件市场；
- 不采购代码签名证书则必须在 README/release 写明 SmartScreen 处理办法。

## 3. 目标形态

```
仓库根
├─ LICENSE / README.md / CONTRIBUTING.md / THIRD_PARTY.md / ROADMAP.md
├─ .github/
│  ├─ workflows/build-win.yml     # tag → NSIS → release 附件
│  └─ ISSUE_TEMPLATE/             # bug / feature / question
├─ models.json                    # 模型清单：来源/大小/SHA256/许可证
├─ eval/public/                   # 公开评测集（授权 + 匿名化）
│  ├─ README.md                   # 素材来源与许可、标注规范
│  └─ run.py                      # 一键跑分，输出与 release 相同的表
└─ desktop/release/               # CI 产物（不入库）
```

## 4. 里程碑

| 里程碑 | 内容 | 退出条件 |
|---|---|---|
| P5-0 总结与就绪 | P4 总结、P5 范围/验收 | 本文 + `docs/p4-summary.md` |
| P5-1 合规与许可 ✅ | LICENSE、CONTRIBUTING、THIRD_PARTY、模型许可清单；实施见 `docs/p5-01-compliance.md` | 每个模型/依赖可追溯到许可证；非商用模型不打包 |
| P5-2 README 与示例 ✅ | 10 分钟跑通、架构图、FAQ、边界说明；实施见 `docs/p5-02-readme-quickstart.md` | 陌生人照做能出片，不需要提问 |
| P5-3 公开评测集 ✅ | 授权素材、标注 ≥20 + 双人一致性、跑分脚本；实施见 `docs/p5-03-public-eval.md`（标注 0/20 待真人） | 他人可复现同一分数；发布结论可转正 |
| P5-4 模型与 Concat 清单 ✅ | models.json + 下载器完善、Concat 地址与 SHA256；实施见 `docs/p5-04-models-concat.md`（Concat URL 待发布填写） | 干净环境按提示下载后可用；断网可跳过 |
| P5-5 CI 与 0.1.0 ✅ | GitHub Actions、tag 自动 release、release notes；实施见 `docs/p5-05-ci-release.md` | tag 后无需本机即可拿到安装包 |
| P5-6 社区化 ✅ | Issue 模板、ROADMAP、最小插件接口、上游协作记录；实施见 `docs/p5-06-community.md` | 新 issue 自带必要信息；需求是否实现可自行判断 |

## 5. 验收标准

### 5.1 合规

1. 仓库根有 AGPL-3.0 `LICENSE`，与 Concat 上游一致；
2. `THIRD_PARTY.md` 列出全部直接依赖与模型：名称/版本/来源/许可证/
   是否随包分发；
3. 非商用或许可证不明的模型一律不进安装包，只在 `models.json` 标注；
4. 公开评测集素材全部有授权记录，不含用户隐私与未授权画面/音频。

### 5.2 文档与可用性

1. 陌生人按 README 在干净 Win10/11 上 10 分钟内完成「安装 → 导入素材 →
   出片」；
2. README 明确「能做什么/不能做什么」，含架构图与 FAQ；
3. 未签名安装包的 SmartScreen 处理写入 README 与 release notes。

### 5.3 评测可复现

1. `eval/public/` 一键跑分，输出与 release notes 中相同的指标表；
2. 人工标注 ≥20 镜头、A/B 双人一致性报告可生成（κ/ICC）；
3. 基线质量门通过，或明确标注「未通过 + 原因 + 计划」；
4. 阈值版本与指纹随 release 冻结，漂移可被检测。

### 5.4 工程化

1. 打 `v0.1.0` tag 后 CI 自动产出 `AgentCut-Setup-0.1.0.exe` 并附到 release；
2. CI 至少跑：`scripts/test_p4_*.py`、前端 `npm run build`、桌面 Node 单测；
3. release notes 含 beta 状态、已知问题、性能基线、质量结论与下一步；
4. Issue 模板要求附日志位置与 `.agentcut` 工程（脱敏后）。

## 6. 依赖与前置

| 依赖 | 状态 | 说明 |
|---|---|---|
| P4 安装包与 sidecar | 完成 | CI 直接复用 `desktop` 构建链 |
| P4-5 发布评测集 | 完成但未转正 | P5-3 换授权素材并补齐标注 |
| 人工标注 | A=11/20、B=0 | P5-3 阻塞项，需真实人力 |
| Concat 0.2.12 下载地址 | 已填 | 官方 GitHub Release 安装器 + 官方 SHA256SUMS 哈希（P5-4） |
| 代码签名证书 | 无 | 可先不签，文档说明 |
| GitHub 仓库与 Actions 额度 | 待确认 | P5-5 前置 |

## 7. 风险

| 风险 | 等级 | 缓解 |
|---|---|---|
| 评测素材版权/隐私 | 高 | 只用自有或明确授权素材，匿名化，记录来源与许可 |
| 人工标注人力不足 | 高 | 先 20 条最小集；双人可先内部两人；标注规范写进 eval README |
| 模型许可证不清（如部分 ASR/视觉模型） | 高 | THIRD_PARTY 逐个核对；不打包仅提供下载链接与许可说明 |
| CI 构建体积大、超时 | 中 | 缓存 pip/npm/Electron；sidecar 与 NSIS 分 job；只传最终 exe |
| 无签名导致用户不敢装 | 中 | README 明示；后续再评估证书 |
| AGPL 传染性误用 | 中 | CONTRIBUTING 说明；不整体 fork OpenFilm/Concat |
| 公开跑分被质疑 | 中 | 一键脚本 + 固定阈值指纹 + 公开原始报告 JSON |

## 8. 开放问题

1. 公开评测集素材来源：自拍/授权素材库/CC0？需要多少条（建议 10～30）？
2. 双人标注由谁承担？是否接受内部两人先完成 A/B？
3. 基线 `lowConfidenceRatio=0.5`：是补 ASR/风格向量让门通过，还是在
   0.1.0 中明确标注「未通过」并把阈值调整留到 0.2？
4. 代码签名：本期是否采购证书？不采购则 README 必须写 SmartScreen 步骤。
5. 插件接口（E6-1）是否进 0.1.0？建议只留最小注册点，完整 SDK 后置。
6. 上游协作（E6-4）先从哪项开始：Concat 导出稳定性还是 API 补全？

## 9. 建议顺序

P5-0 → P5-1（合规）→ P5-2（README）→ P5-3（公开评测，含标注）
→ P5-4（模型/Concat 清单）→ P5-5（CI + 0.1.0）→ P5-6（社区化）。

P5-1 与 P5-2 可并行；P5-3 的标注采集可与 P5-4/P5-5 并行，但发布 0.1.0
前必须完成 P5-3 的跑分复现。

## 10. 交接清单

- 读：`docs/p4-summary.md`、`docs/p4-00-readiness.md`、
  `docs/p4-05-quality-release.md`、`docs/p4-06-release-acceptance.md`；
- 跑：`python scripts/test_p4_release.py`（完整验收）、
  `python scripts/test_p4_quality.py`（质量回归）、
  `python scripts/build_release_eval.py --reuse --refresh-baseline`
  （重新检测基线）；
- 关键约束：IR v2 唯一合同、`.agentcut` 目录包、Concat AGPL 首次下载、
  不复制参考画面/音频、不做生成式视频、公开素材必须有授权。
