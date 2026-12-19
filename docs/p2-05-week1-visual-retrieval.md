# P2 第一周：视觉向量与三路检索

> 状态：第一周完成（2026-12-03）
> 2026-12-04 更新：第二周已补齐文本向量、接入 rank，并得到融合评测结论，
> 见 `docs/p2-08-week2-visual-rank.md`。
> 目标：把「评测集 → 视觉向量 → 文本/视觉/融合检索 → 跑分」这条链路跑通，
> 并用现有 48 个镜头做冒烟。
> 前置：`docs/p2-04-visual-eval.md`、`docs/p2-03-ir-v2.md`

## 1. 本週交付

| 交付 | 位置 | 说明 |
|---|---|---|
| 视觉向量表 | `agentcut/library/db.py` | 新增 `shot_vectors`，按镜头 + 模型 + 帧位存 BLOB |
| 视觉推理 | `agentcut/library/visual.py` | SigLIP2 多帧抽帧、嵌入、聚合、余弦检索 |
| 三路检索 | `agentcut/library/retrieval.py` | keyword / text / visual / fusion（RRF） |
| 评测包 | `agentcut/eval/` | 数据加载、指标、跑分、抽样与标注模板 |
| CLI | `agentcut/cli.py` | `visual`、`eval prepare|smoke|retrieval`、`search --mode` |
| API | `agentcut/server/app.py` | 检索支持 `mode`，新增 `/api/library/visual` |
| 评测数据 | `eval/` | README、rubric、示例、冒烟查询、报告 |
| 回归 | `scripts/test_p2.py` | 向量表、余弦、RRF、指标、数据加载 |

## 2. 模型与索引

| 项 | 取值 |
|---|---|
| 视觉模型 | `google/siglip2-base-patch16-224`（fastembed / ONNX，768 维） |
| 文本模型 | `BAAI/bge-small-zh-v1.5`（fastembed / ONNX，512 维） |
| 抽帧 | 每镜头 0.15 / 0.5 / 0.85 三帧 |
| 聚合 | 三帧归一化后取均值，再归一化；`frame='agg'` |
| 存储 | `shot_vectors(shot_id, model, frame, dim, vector)` |
| 当前索引 | 45 个镜头 / 135 帧（素材库共 48 镜头、47 个关键帧） |

关键设计：

- 视觉与文本向量**分表分模型**，切换模型不重建库；
- 模型缺失、下载失败、索引为空都**不报错**，检索自动降级；
- 文本模型加载失败会被记住，避免在批量查询里反复重试下载。

## 3. 检索模式

| 模式 | 召回 | 分数 |
|---|---|---|
| `keyword` | 文件名 + 转写 LIKE | 恒定 1.0 |
| `text` | BGE 文本向量余弦 | 余弦相似度 |
| `visual` | SigLIP2 文本 → 镜头向量余弦 | 余弦相似度 |
| `fusion` | 关键词 + 文本 + 视觉 | RRF（k=60） |

`auto`：视觉索引存在时用 `fusion`，否则用 `text`。
每个结果带 `scores`，界面可以展示「这句话为什么排第一」。

```bash
python -m agentcut search "林则徐" --mode visual --n 5
python -m agentcut search "健康养生" --mode fusion --n 10
```

## 4. 评测集

```bash
# 抽样 47 个可用镜头，生成标注模板与联系表
python -m agentcut eval prepare --limit 50

# 用现有转写生成弱标签冒烟查询
python -m agentcut eval smoke --limit 30

# 跑分
python -m agentcut eval retrieval \
  --queries eval/annotations/smoke_queries.jsonl --mode fusion --k 10
```

`eval/annotations/contact_sheet.html` 可直接在浏览器打开，对照 `eval/rubric.md` 打分。

## 5. 冒烟结果

### 5.1 弱标签集（11 条，查询 = 镜头转写）

| 模式 | Recall@10 | MRR | nDCG@10 |
|---|---|---|---|
| keyword | 1.000 | 1.000 | 1.000 |
| text | 1.000 | 1.000 | 1.000 |
| visual | 0.182 | 0.045 | 0.078 |
| fusion | 1.000 | 1.000 | 1.000 |

**这些数字不能作为效果结论**：查询直接来自转写，关键词与文本路天然命中；
视觉路没有见过文字，所以分数低是预期现象。它只证明「转写 → 查询 → 三路 → 指标」链路通了。

### 5.2 示例集（4 条，标签待人工确认）

| 模式 | Recall@10 | MRR | nDCG@10 |
|---|---|---|---|
| text | 0.393 | 0.500 | 0.403 |
| visual | 0.444 | 0.375 | 0.420 |
| fusion | 0.480 | 0.525 | 0.493 |

样本仅 4 条，置信区间很宽；只能说明融合在示例上不低于单路，**不能**据此上线。

## 6. 降级与已知问题

| 问题 | 现状 | 处理 |
|---|---|---|
| 文本向量只覆盖 27/48 镜头 | 早期索引部分素材未生成嵌入 | 下一周补跑嵌入 |
| 视觉索引覆盖 45/48 | 3 个镜头无关键帧或关键帧不可读 | 重索引或手工补帧 |
| SigLIP2 相似度绝对值偏低 | 约 0.10–0.13 | 用排序而非阈值；后续做分数校准 |
| 下载受 HF 镜像限流 | 首次下载多次重试 | 已缓存；文档注明镜像与重试 |
| 弱标签污染 | smoke 集分数虚高 | 与人工集分开目录、报告标注 `split` |
| 无审美/连续性指标 | 本週只做检索 | 下一週接 rubric 与序列评估 |

## 7. 下一週

1. 标注首批 50 个镜头，校准 rubric；再扩到 300；
2. 写 100 条人工查询（四类各 25），冻结素材库；
3. 补齐 48 个镜头的文本与视觉向量；
4. 把视觉分接入 `rank` 的七项打分，保持分数可解释；
5. 对 `text / visual / fusion` 出正式对比报告，按项目切分训练/测试；
6. 评估连续性：屏幕方向、视线、环境一致性。

## 8. 复现命令

```bash
python -m agentcut visual
python -m agentcut eval prepare --limit 50
python -m agentcut eval smoke --limit 30
python -m agentcut eval retrieval --queries eval/annotations/smoke_queries.jsonl --mode keyword
python -m agentcut eval retrieval --queries eval/annotations/smoke_queries.jsonl --mode text
python -m agentcut eval retrieval --queries eval/annotations/smoke_queries.jsonl --mode visual
python -m agentcut eval retrieval --queries eval/annotations/smoke_queries.jsonl --mode fusion
python scripts/test_p2.py
```
