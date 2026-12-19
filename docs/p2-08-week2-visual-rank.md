# P2 第二周：向量补齐、视觉分接入 rank 与融合结论

> 状态：第二周完成（2026-12-04）
> 目标：补齐文本/视觉向量覆盖，把视觉分接入 `rank`，并用现有样本验证融合是否真的更好。
> 前置：`docs/p2-05-week1-visual-retrieval.md`

## 1. 本週交付

| 交付 | 位置 | 说明 |
|---|---|---|
| 文本向量补齐 | `agentcut/library/embed.py` | 新增 `embed_missing`；48/48 镜头有 BGE 向量 |
| 视觉向量补齐 | `agentcut/library/visual.py` | 无关键帧镜头也尝试从视频抽帧；46/48 有视觉向量 |
| 视觉分接入 | `agentcut/rank.py` | 新增 `visual` 维度，权重 0.10，语义降到 0.30 |
| 混合召回 | `agentcut/rank.py` | `recall` 同时收文本/关键词/视觉，按 shot 合并分数 |
| 融合策略 | `agentcut/library/retrieval.py` | 改为「文本前 N 内做视觉重排」，避免视觉挤掉文本召回 |
| CLI | `agentcut/cli.py` | 新增 `embed`；`rank` 输出视觉分 |
| 前端 | `web/src/components/ScoreBars.tsx` | 候选评分条新增「视觉」 |
| 回归 | `scripts/test_p2.py` | 覆盖视觉分进入 `rank`、权重和为 1 |

## 2. 当前索引

| 项 | 结果 |
|---|---|
| 镜头总数 | 48 |
| 文本向量 | 48/48 |
| 视觉向量 | 46/48（2 个镜头视频不可读/无可用帧） |
| 视觉模型 | `google/siglip2-base-patch16-224`，768 维 |
| 文本模型 | `BAAI/bge-small-zh-v1.5`，512 维 |

补齐命令：

```bash
python -m agentcut embed    # 只补缺失的文本向量
python -m agentcut visual   # 只补缺失的视觉向量
```

## 3. rank 打分变化

七项变八项：

| 维度 | 旧权重 | 新权重 |
|---|---|---|
| 语义 | 0.40 | 0.30 |
| 视觉 | — | 0.10 |
| 时长 | 0.20 | 0.20 |
| 景别 | 0.15 | 0.15 |
| 画质 | 0.10 | 0.10 |
| 多样 | 0.10 | 0.10 |
| 画幅 | 0.03 | 0.03 |
| 授权 | 0.02 | 0.02 |

`rank` 输出的 `parts` 现在包含 `visual`，示例：

```
语义0.45 视觉0.11 时长1.00 景别0.60 画质0.73 多样1.00 画幅1.00 授权0.50
```

视觉分来自 SigLIP2 文本→镜头余弦；没有视觉向量或模型不可用时为 0，不阻塞原链路。

## 4. 融合策略调整

第一版 RRF 直接把 visual 独有结果混进前 N，结果在示例集上把文本已召回的相关镜头挤出窗口。
第二版改为：

1. 文本/关键词先取前 N（RRF 加权：text 1.0、keyword 0.8）；
2. 视觉只给这 N 个候选加分（权重 0.10）；
3. 只有文本候选不足 N 时，才用视觉独有结果补位。

这样保证 **融合不会降低文本召回**，视觉只负责在候选中重排。

## 5. 评测结果（示例集，标签待人工确认）

4 条示例查询，K=10：

| 模式 | Recall@10 | MRR | nDCG@10 |
|---|---|---|---|
| text | **0.870** | **1.000** | **0.871** |
| visual | 0.444 | 0.375 | 0.420 |
| fusion（视觉重排 0.10） | 0.870 | 0.875 | 0.829 |

结论：

- 融合的召回与纯文本持平，没有提升；
- 视觉重排让 MRR/nDCG 略降；
- 当前视觉路在「转写型查询」上帮助有限，不能宣称融合更好。

冒烟集（弱标签，仅验证链路）：

| 模式 | Recall@10 |
|---|---|
| text | 1.000 |
| visual | 0.182 |
| fusion | 1.000 |

## 6. 结论与决策

1. **视觉分已接入 rank，但默认只占 0.10**，属于「轻量重排特征」；
2. **不把 fusion 作为默认获胜方案**；当前默认 `auto` 仍会走 fusion，但视觉权重低，
   且不会降低文本召回；
3. **要证明视觉价值，必须等人工查询集**：至少 100 条、四类查询、按项目切分；
4. 下一轮优先比较 Chinese-CLIP / SigLIP2 的文本-图像对齐质量，而不是继续调权重；
5. 视觉可以作为「无转写素材」的主检索路，这条场景的评测单独做。

## 7. 下一週

1. 标注首批 50 个镜头，校准 rubric；再扩到 300；
2. 写 100 条人工查询，冻结素材库；
3. 对 text / visual / fusion 出正式对比报告（带置信区间与显著性）；
4. 根据人工集重新定 `visual` 权重与是否启用融合；
5. 评估「无转写素材」场景的视觉召回；
6. 研究 Chinese-CLIP 作为中文文本-图像对齐的备选。

## 8. 复现

```bash
python -m agentcut embed
python -m agentcut visual
python -m agentcut rank examples/script/talk44_query.json --top 1
python -m agentcut eval retrieval --queries eval/annotations/query.example.jsonl --mode text
python -m agentcut eval retrieval --queries eval/annotations/query.example.jsonl --mode visual
python -m agentcut eval retrieval --queries eval/annotations/query.example.jsonl --mode fusion
python scripts/test_p2.py
```
