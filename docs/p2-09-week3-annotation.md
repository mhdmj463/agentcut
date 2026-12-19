# P2 第三周：人工评测工作台

> 状态：标注工具完成，等待人工标注（2026-12-05）
> 目标：让 50 个镜头的 rubric 校准可高效完成，并能自动检查一致性。
> 前置：`docs/p2-04-visual-eval.md`、`docs/p2-08-week2-visual-rank.md`

## 1. 本週交付

| 交付 | 位置 | 说明 |
|---|---|---|
| 标注页面 | `agentcut/eval/annotate.html` | 图像 + 字段 + 进度 + 自动保存，键盘可操作 |
| 标注数据层 | `agentcut/eval/annotate.py` | 读写、校验、进度、Cohen's κ、ICC(2,1) |
| 标注 API | `agentcut/server/app.py` | `/annotate`、`/api/annotate/file|save|validate` |
| 双人文件 | `eval/annotations/shots.A.jsonl`、`shots.B.jsonl` | 各 47 条，用于校准与一致性 |
| CLI | `agentcut/eval/cli.py` | `annotators`、`validate`、`agreement` |
| 回归 | `scripts/test_p2.py` | 标注进度、保存、κ、ICC、页面与 API |

## 2. 当前样本

| 项 | 数量 |
|---|---|
| 素材库镜头 | 48 |
| 有可用关键帧 | 47 |
| `shots.A.jsonl` / `shots.B.jsonl` | 各 47 条 |
| 已完成 | 0/47（等待人工） |
| 目标 | 300 镜头（需先导入更多素材） |

**注意**：当前素材库只有 48 个镜头，无法直接凑到 300。校准阶段先用 47 个，
完成 rubric 后再导入新素材扩到 300；不要为了凑数重复标注同一镜头。

## 3. 使用流程

```bash
# 1. 生成/刷新待标注镜头与联系表
python -m agentcut eval prepare --limit 50

# 2. 复制成 A/B 双人文件（当前各 47 条）
python -m agentcut eval annotators --limit 50

# 3. 启动本地服务
python -m agentcut serve --port 8765

# 4. 浏览器打开
#    http://127.0.0.1:8765/annotate
```

页面操作：

- 顶部选择 `shots.A.jsonl` 或 `shots.B.jsonl`，填写标注员；
- 逐个镜头填写：审美 1–5、技术 1–5、景别、可用性、运动、连续性、内容标签、备注；
- `1–5` 快捷键填审美，`←/→` 切换，`Ctrl+S` 保存；
- 切换下一条时默认自动保存；
- 进度条显示已完成数量。

并发注意：A/B 两位标注员应各自选择自己的文件；**不要两人同时保存同一个文件**，
服务端按整文件写回，同时写会互相覆盖。

## 4. 校验与一致性

```bash
# 完整性 + 取值范围
python -m agentcut eval validate --file shots.A.jsonl

# 双人一致性（分类字段 κ，评分字段 ICC）
python -m agentcut eval agreement --a shots.A.jsonl --b shots.B.jsonl
```

判定门槛（与评测规范一致）：

| 字段类型 | 指标 | 门槛 |
|---|---|---|
| 景别、可用性、运动类型、环境 | Cohen's κ | ≥ 0.60 |
| 审美、技术、运动强度 | ICC(2,1) | ≥ 0.70 |

不达标时：先修订 `eval/rubric.md`，再重标，不要直接进入 300 或模型调参。

## 5. 本周人工任务

1. A/B 两位标注员各自完成 47 条；
2. 跑 `agreement`，记录每个字段的 κ/ICC；
3. 抽查分歧最大的 10 条，讨论并修订 rubric；
4. 修订后重标分歧项；
5. rubric 稳定后，导入更多素材，扩到 300；
6. 同步写 100 条人工查询（四类各 25）。

## 6. 已验证

- 本地服务 `/annotate` 页面可打开；
- 关键帧正常显示；
- 选择审美/景别/技术/可用性后提示「本节已填完」；
- 保存后进度从 0/47 变为 1/47，并出现「已保存」；
- 测试用的标注已重置，A/B 均回到 0/47。

## 7. 下一阶段

- rubric 稳定后：补 300 镜头、100 查询，冻结素材库；
- 跑 text / visual / fusion 正式对比，按项目切分并报告置信区间；
- 根据结果决定视觉权重与是否启用融合；
- 完成后进入 P2.5 IR v2。

## 8. 复现

```bash
python -m agentcut eval prepare --limit 50
python -m agentcut eval annotators --limit 50
python -m agentcut serve --port 8765
python -m agentcut eval validate --file shots.A.jsonl
python -m agentcut eval agreement --a shots.A.jsonl --b shots.B.jsonl
python scripts/test_p2.py
```
