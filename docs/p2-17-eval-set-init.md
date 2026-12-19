# 评测集初始化与首轮基线（P2.6 E13-8 追加）

> 日期：2026-12-08
> 范围：从参考片/Profile 生成评测集模板、suite 清单与首轮基线。
> 上游：`docs/p2-15-imitation-eval.md`（E13-6 指标与质量门）、
> `docs/p2-16-runtime-quality-gate.md`（E13-7 运行时门）。

## 1. 目标与边界

E13-6 的三组指标需要「参考片 + 真值 + 人工评分 + 产物」，手工搭集容易
漏文件、路径写错。E13-8 提供一条命令生成可复现的评测集骨架：

```
参考视频 或 ReferenceProfile.json
        ↓
profiles/ + truth/ + human/ + suite.json + baseline.json
```

本批不做：

- 不自动生成真实人工真值：truth 由 Profile 派生，只能做**自洽基线**；
- 不虚构人工评分：human 模板全部为 null，保持 skipped；
- 不自动跑 auto 产物：plan/mapping/ir/autoReport 由用户跑完后填入；
- 不修改阈值：baseline 只记录当前 `THRESHOLDS` 快照。

## 2. 产物

```
eval/cases/<name>/
├─ suite.json
├─ baseline.json
├─ profiles/<id>.reference.json
├─ truth/<id>.truth.json
└─ human/<id>.human.json
```

`suite.json` 的每个 case 含 `id / split / profile / truth / human`，
并带 `sourceKind`（video/profile）。`instructions` 字段写明下一步：
修订 truth、填写 human、补 plan/mapping/ir/autoReport。

## 3. 模板规则

### 3.1 truth

- `beats`：取 Profile 的 `start / end / role`；
- `shotLengths`：取 `pacing.shotLengths`；
- `shotSizeDistribution`：取 `visual.shotSizeDistribution`；
- 固定 `reviewRequired: true` 与说明，提醒这不是人工真值。

### 3.2 human

```json
{
  "reviewRequired": true,
  "likeness": null,
  "wouldPublish": null,
  "manualEdits": null,
  "crashRecovery": null
}
```

null 会被评测层跳过，不会误判为低分。

### 3.3 baseline

- 立即跑一次 `evaluate_suite`；
- 保存 `thresholds`（当前质量门阈值快照）与完整 `report`；
- 由于 truth 来自 Profile，reference 指标是自洽基线（通常召回 1、
  JS/L1 = 0），不能当作真实准确率。

## 4. CLI

```bash
# 目录：批量处理视频与 Profile
python -m agentcut eval init-suite eval/refs --out eval/cases/v1 \
  --split baseline

# 单个 Profile，跳过视频拆解与 ASR
python -m agentcut eval init-suite ref.reference.json \
  --out eval/cases/one --no-asr

# 只生成模板，不跑基线
python -m agentcut eval init-suite eval/refs --out eval/cases/v1 \
  --no-baseline
```

- 目录输入只扫描顶层 `.mp4/.mov/.mkv/.webm/.m4v/.avi` 与 `.json`；
- `.reference.json` 的 id 会去掉后缀；非法字符替换为 `-`；
- 重名自动加 `-2`、`-3`；
- 视频输入复用 E13-1 的 `analyze_reference`，`--no-asr` 可跳过转写；
- 生成后打印 case 数与首轮质量门结果。

## 5. 测试

```bash
python scripts/test_imitation_eval.py
```

新增覆盖：

1. 目录批量生成 profile/truth/human/suite；
2. truth 标记待复核、节拍来自 Profile、human 为 null 模板；
3. baseline 自洽通过、阈值快照与 2 case 报告；
4. 重名自动加后缀；
5. 不支持的输入报错；
6. `init-suite` CLI 退出码与 suite 写出。

回归：`test_imitation_auto`、`test_imitation`、`test_imitation_map`、
`test_reference`、`test_ir_v2`、`test_v2_executor`、`test_e3`、`test_e4`
全部通过。

## 6. 已知边界与下一步

- truth 仍是 Profile 派生，需要人工修订后才能作为真实基准；
- human 评分需要人工填写，无法自动生成；
- 未自动发现 `<参考片>-auto` 交付目录，产物需手动填入 case；
- 下一步：用真实参考片搭 10–30 条 case，人工修订 truth、补齐 human 与
  auto 产物，跑 suite 后冻结阈值。
