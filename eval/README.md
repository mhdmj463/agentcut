# AgentCut 视觉检索评测集

P2 的第一交付物是**可重复的评测**，不是模型。本目录只放数据、模板与报告，代码在
`agentcut/eval/`。

## 目录

```
eval/
├─ README.md                  本文件
├─ rubric.md                  标注口径（必须与代码指标一致）
├─ annotations/
│  ├─ shots.todo.jsonl        待标注镜头（由 prepare 生成）
│  ├─ contact_sheet.html      联系表，浏览器直接打开
│  ├─ smoke_queries.jsonl     弱标签冒烟查询（由 smoke 生成）
│  ├─ queries.jsonl           人工查询集（需自己补，目标 ≥100 条）
│  ├─ query.example.jsonl     查询格式示例
│  └─ shot_annotation.example.jsonl  镜头标注格式示例
├─ cases/                     端到端工程（后续）
└─ reports/                   跑分输出（自动生成）
```

## 工作流

1. **抽样 50 个镜头校准 rubric**

   ```
   python -m agentcut eval prepare --limit 50
   ```

   输出 `shots.todo.jsonl` 与 `contact_sheet.html`。先标 50 个，检查标注口径是否存在歧义，
   再扩到 300。

2. **人工标注**

   先生成 A/B 双人文件，再启动标注工作台：

   ```
   python -m agentcut eval annotators --limit 50
   python -m agentcut serve --port 8765
   ```

   浏览器打开 `http://127.0.0.1:8765/annotate`，选择 `shots.A.jsonl` / `shots.B.jsonl`，
   逐个镜头填写。字段含义见 `rubric.md`。

   标完用命令检查：

   ```
   python -m agentcut eval validate --file shots.A.jsonl
   python -m agentcut eval agreement --a shots.A.jsonl --b shots.B.jsonl
   ```

3. **建立查询集**

   按 `query.example.jsonl` 写 `queries.jsonl`，目标 100 条，四类各 25：
   字面物体、动作、场景/氛围、编辑意图。每条给 `relevantShots` 或 `graded`。

4. **建视觉索引**

   ```
   python -m agentcut visual
   ```

   默认 SigLIP2（`google/siglip2-base-patch16-224`），每镜头首/中/尾三帧。

5. **跑分**

   ```
   python -m agentcut eval retrieval --queries eval/annotations/queries.jsonl --mode text
   python -m agentcut eval retrieval --queries eval/annotations/queries.jsonl --mode visual
   python -m agentcut eval retrieval --queries eval/annotations/queries.jsonl --mode fusion
   ```

   报告写到 `eval/reports/`。

6. **冒烟（只验证链路）**

   ```
   python -m agentcut eval smoke --limit 30
   python -m agentcut eval retrieval --queries eval/annotations/smoke_queries.jsonl --mode fusion
   ```

   弱标签来自镜头转写本身，**不能**当作效果结论。

## 判定

- 融合相对纯文本：`Recall@10` 绝对提升 ≥ 10 个百分点，或相对提升 ≥ 20%；
- 否则视觉只作为重排特征，不宣称「更懂画面」；
- 所有指标带 95% bootstrap 置信区间；
- 测试集按项目隔离，禁止同项目跨集。

## 注意

- `shotId` 是素材库数据库主键，重建索引后可能变化；正式评测前先冻结素材库。
- 标注是主观的：首批必须双人重叠 20%，分类字段 κ ≥ 0.6、评分类 ICC ≥ 0.7。
- 没有人工标注的分数，只能叫「冒烟」，不能叫「评测」。
