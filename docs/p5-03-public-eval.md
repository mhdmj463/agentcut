# P5-3 公开评测集

> 日期：2026-12-13
> 前置：P5-2 README 与示例（`docs/p5-02-readme-quickstart.md`）
> 回归：`python scripts/test_p5_public_eval.py`

## 1. 目标

让评分**可复现、可审计**：素材有授权登记与完整性校验，任何人能在干净
环境跑出同一份分数卡；人工标注由真人完成，未达标明确记为未通过。

退出条件（`docs/p5-00-readiness.md`）：他人可复现同一分数；发布结论可
转正。

## 2. 交付物

| 文件 | 内容 |
|---|---|
| `agentcut/eval/public.py` | 公开评测集核心：素材生成/登记/核验、评测集构建、标注模板与进度、报告与分数卡 |
| `eval/public/run.py` | 一键跑分入口（`--refresh` / `--json` / `--strict`） |
| `scripts/build_public_eval.py` | 构建 + 跑分脚本（与 run.py 同一实现） |
| `eval/public/assets/clips/*.mp4` | 24 条合成片段：talk 8 / broll 8 / vertical 8 |
| `eval/public/assets.json` | 素材登记：license、author、时长、尺寸、SHA256 |
| `eval/public/suite.json` + `profiles/truth/human` | 评测集（复用 `cases.init_suite`，`split=public`） |
| `eval/public/annotations/*` | 24 个镜头的 A/B/todo 模板、剧照与联系表 |
| `eval/public/report.json` | 跑分报告：指标 + 素材核验 + 标注进度 + verdict |
| `eval/public/scorecard.md` | 人读分数卡（与 release notes 同口径） |
| `scripts/test_p5_public_eval.py` | 8 组回归 |

## 3. 设计要点

1. **素材零依赖、可复现**：默认片段由 FFmpeg `color` 源生成（纯色、
   不同时长与画幅），许可证 CC0-1.0、作者登记为本项目贡献者；无需下载
   任何外部素材，任何人跑 `--refresh` 都能得到同样文件（SHA256 一致）。
2. **授权与完整性绑定**：`assets.json` 逐条登记 license/author/sha256，
   `verify_assets` 在每次跑分前核验；篡改文件会被判为不可发布。
3. **不另造指标口径**：直接复用 `quality.evaluate_suite` 与
   `THRESHOLDS`/指纹，报告中的阈值版本与发布说明完全一致。
4. **诚实报告已知缺口**：合成片段无台词与风格向量，`styleCosine` 跳过、
   `lowConfidenceRatio` 失败；分数卡明确写出这是评分链路验证而非模型
   准确率。
5. **人工标注不可伪造**：只统计真人填写且字段完整的记录；目标 20 个
   可比镜头。两人时按双人一致性（κ ≥ 0.6、ICC ≥ 0.7）；只有一名
   标注员时改用两轮盲标（间隔 ≥24h，κ ≥ 0.7、ICC ≥ 0.75），并在报告
   中写明 `mode=single` 与 caveat——详见
   `docs/annotation-single-annotator.md`；`--strict` 未达标退出码 3。
6. **一致性工具可复用**：`agentcut eval agreement` 新增 `--json` /
   `--out` / `--target`，输出与公开评测同一判定口径。

## 4. 本次结果

| 项 | 值 |
|---|---|
| 素材 | 24 条，CC0-1.0，SHA256 全部通过 |
| 覆盖 | talk 8 / broll 8 / vertical 8 |
| 评测 case | 24（`split=public`） |
| roleRecall / pacingDistance / shotSizeL1 | 1.0 / 0.0 / 0.0 通过 |
| styleCosine | skipped（无风格向量） |
| lowConfidenceRatio | 0.6667（阈值 0.2）未通过——预期 |
| 人工标注 | A 0 / B 0，可比 0/20 |
| verdict | **未通过**：基线 1 项 + 人工标注 1 项 |

阈值版本 `2026.12-p4.5`，指纹 `4a8010c4c9f1…`，与 P4-5 完全一致。

## 5. 复现与维护

```bash
python eval/public/run.py                 # 复用素材跑分
python eval/public/run.py --refresh       # 重建片段/评测集
python eval/public/run.py --json          # 机器可读
python eval/public/run.py --strict        # CI 用，未达标退出 3
python scripts/test_p5_public_eval.py     # 回归
```

换用自有素材时：把片段放进 `assets/clips/`，在 `assets.json` 补齐
`license`、`author`、`sha256`，再 `--refresh` 重建评测集。**未授权素材
不得进入本目录。**

## 6. 遗留与下一步

- 人工标注 0/20 是唯一需要真人的阻塞项：用 `/annotate` 完成两轮盲标
  （或双人 A/B），补齐后重跑 `run.py` 才会把 κ/ICC 纳入判定；
- 合成片段的 `lowConfidenceRatio` 失败源于无声轨/无台词，若要让基线门
  通过，需要替换为带语音的授权素材或启用 ASR；
- 公开评测与内部 release 评测（`.agentcut/eval/release`）是两套数据，
  口径一致、互不覆盖；
- 待 P5-5 CI 接入 `run.py --strict` 后，每次 PR 自动产出分数卡。
