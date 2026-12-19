# 运行时质量门接入 auto（P2.6 E13-7 追加）

> 日期：2026-12-08
> 范围：把 E13-6 的质量门接到一键出片入口，不达标不进入默认极简模式。
> 上游：`docs/p2-15-imitation-eval.md`（E13-6 评测与质量门）、
> `docs/p2-14-zero-basis-auto.md`（E13-5 一键全自动）。

## 1. 目标与边界

E13-6 的 suite 评测需要人工真值、模仿产物与评分，无法在一次一键出片里
全部拿到。E13-7 补的是**运行时门**：只判定本次交付能否直接作为极简成片。

运行时门只看四项可即时获得的证据：

- 自检问题数（黑帧、静帧、字幕溢出、响度等）；
- 渲染校验问题数（`verify` 的片段/时长偏差）；
- 违规数（复用参考画面/音频/台词）；
- 首次出片耗时（可选上限，默认只记录）。

不做：参考拆解/模仿指标（需要 truth/human），这些仍由
`python -m agentcut eval suite` 离线判定。

## 2. 模式与语义

| 模式 | 不达标时 | 退出码 | 适用 |
|---|---|---|---|
| `strict`（默认） | `deliveryMode=review` | 1 | 默认极简模式，不达标即拦下 |
| `warn` | `deliveryMode=review` | 0 | 灰度/内部使用，保留提示 |
| `off` | 不判定，始终 minimal | 0 | 调试或已确认的批量任务 |

白名单命中时跳过判定，`qualityGate.mode=allowlist`，交付模式为 minimal。

`deliveryMode` 只有两种：

- `minimal`：默认极简交付，可直接发布；
- `review`：转入人工复核，成片与报告仍会生成，但不计为「一键完成」。

## 3. 配置

### 3.1 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `AGENTCUT_QUALITY_MODE` | `strict` | off / warn / strict |
| `AGENTCUT_QUALITY_ALLOWLIST` | 空 | 逗号分隔的项目名白名单 |
| `AGENTCUT_MAX_CHECK_ISSUES` | 0 | 允许的自检问题数 |
| `AGENTCUT_MAX_RENDER_ISSUES` | 0 | 允许的渲染校验问题数 |
| `AGENTCUT_MAX_VIOLATIONS` | 0 | 允许的违规数 |
| `AGENTCUT_MAX_ELAPSED` | 空 | 首次出片耗时上限（秒） |

### 3.2 CLI

```bash
# 默认 strict：不达标返回 1，并标记人工复核
python -m agentcut auto ref.mp4 --topic "手机摄影"

# 灰度：不达标只提示，仍返回 0
python -m agentcut auto ref.mp4 --topic "手机摄影" --quality-mode warn

# 已验证项目走白名单
python -m agentcut auto ref.mp4 --topic "手机摄影" \
  --quality-allowlist "my-channel,client-a"

# 允许少量提示，或限制首片耗时
python -m agentcut auto ref.mp4 --topic "手机摄影" \
  --max-check-issues 1 --max-elapsed 90
```

项目名取参考文件名（去掉 `.reference` 后缀），与交付目录名一致。

## 4. auto 行为

报告 `imitation-report.json` 新增：

```json
{
  "ok": false,
  "technicalOk": true,
  "deliveryMode": "review",
  "qualityGate": {
    "kind": "runtime_quality_gate",
    "mode": "strict",
    "ok": false,
    "reasonsText": ["自检问题 2 项，上限 0"],
    "metrics": {
      "selfCheckIssues": 2,
      "renderIssues": 0,
      "violations": 0,
      "elapsedSeconds": 19.9
    }
  },
  "decisions": [{"decision": "qualityGate", "value": "review"}]
}
```

- `technicalOk`：自检与渲染校验是否通过；
- `ok`：技术结果 **且** 质量门策略允许成功；
- CLI 退出码与 `ok` 一致；`warn` 模式下即使 `deliveryMode=review` 也返回 0；
- 报告、工程、成片、样片照常交付，便于人工复核。

## 5. 与 E13-6 的关系

- E13-6 的 `evaluate_auto` 现在把 `deliveryMode=review` 视为未完成：
  `completionRate` 只统计真正进入极简交付的 case；
- 离线 suite 继续负责拆解/模仿指标与阈值冻结；
- 运行时门只覆盖全自动组中可即时测得的项，两者互补。

## 6. 测试

```bash
python scripts/test_imitation_auto.py
```

新增覆盖：

1. 运行时门：达标极简、自检超限转复核、warn/off、白名单、耗时超限；
2. auto 三种模式：strict 失败、warn 返回 0 但标记 review、off 始终极简；
3. 白名单项目走极简；
4. 报告字段 `deliveryMode` / `technicalOk` / `qualityGate`；
5. E13-6 评测把 review 计为未完成。

回归：`test_imitation_eval`、`test_imitation`、`test_imitation_map`、
`test_reference`、`test_ir_v2`、`test_v2_executor`、`test_e3`、`test_e4`
全部通过。

## 7. 已知边界与下一步

- 运行时门拿不到 truth/human，无法即时判断「像不像」；需要离线 suite；
- 白名单是静态配置，不做按题材/客户动态下发；
- 目前不自动重跑；失败即转复核，后续可加「按原因自动重试一次」；
- 下一步建议积累 review 案例，统计失败原因分布，再决定是否放宽
  `max_check_issues` 或调整自检阈值。
