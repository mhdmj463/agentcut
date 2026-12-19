# 10 分钟跑通示例

目标：用你自己的素材 + 本目录的示例脚本，走完
「索引 → 脚本解析 → 装配 → 导出」全链路，得到一个可播放的 MP4。

## 准备

| 项 | 要求 |
|---|---|
| 素材 | 3～10 个你有权使用的视频片段，放进一个目录（例如 `D:\media\demo`） |
| 脚本 | 本目录的 `script.txt`（原创示例口播稿，可直接用或替换成你的稿子） |
| 应用 | 安装包（普通用户）或源码环境（开发者，见根 README） |
| 模型 | 首次索引时按提示下载；网络受限可先跳过 ASR |

## 路径 A：图形界面（推荐）

1. **新建项目**：项目主页 → 新建项目，选择项目目录（建议空目录）；
2. **导入素材**：编辑器中导入你的素材目录；
3. **建立索引**：等待扫描与转写完成；缺模型时按提示下载，或跳过 ASR；
4. **生成 IR**：切到「脚本」标签，粘贴 `script.txt` 内容 → 生成 IR，
   得到带素材、节奏、字幕的初剪时间线；
5. **微调**：预览窗口检查；不满意的单元可局部重生成，先锁定的片段不受影响；
6. **导出**：点导出，首次按引导下载 Concat；产物为 MP4 + SRT + FCPXML；
7. **验证**：用系统播放器打开 MP4，确认画面、字幕、时长符合预期。

## 路径 B：命令行

在仓库根目录执行（把素材目录换成你的路径）：

```bash
# 1) 建索引：扫描素材、切镜头、转写、建向量（约 1～3 分钟，取决于素材量）
python -m agentcut index D:\media\demo
#   网络受限时：python -m agentcut index D:\media\demo --no-asr --no-embed

# 2) 解析脚本：产出句级语义单元
python -m agentcut script examples/quickstart/script.txt --out work/units.json

# 3) 生成检索意图
python -m agentcut query work/units.json --out work/query_plan.json

# 4) 装配时间线：检索 + 排序 + 节奏 + 字幕 → IR v2
python -m agentcut assemble work/query_plan.json --out work/ir.json

# 5) 导出成片（需要 Concat；首次按提示下载）
python -m agentcut build work/ir.json --name quickstart
#   只建工程不导出：加 --no-export

# 6) 校验：查看工程时间线与 IR 一致性
python -m agentcut inspect <输出工程目录> --plan work/ir.json
```

每一步都会打印产物路径；`work/ir.json` 是唯一时间线合同，可以直接在
编辑器中打开继续调整。

## 验证清单

- `work/units.json` 中能看到多个语义单元（脚本被正确断句）；
- 装配报告（`work/ir.report.json`）中每个单元都有选中的素材；
- MP4 可播放、字幕与语音/画面对齐、时长与脚本量级一致；
- 导出页的发布质量结论可打开查看（未通过时会列出原因）。

## 排错

| 现象 | 处理 |
|---|---|
| 模型下载失败 | 设 `HF_ENDPOINT=https://hf-mirror.com` 重试，或 `--no-asr --no-embed` |
| 检索不到素材 | 确认索引覆盖该目录；素材文件名/备注尽量有语义；必要时补 BGE 向量 |
| 提示 Concat 未安装 | 在模型管理页下载，或按 `docs/p4-04-packaging.md` 导入离线包 |
| 导出失败但工程已生成 | 用 `agentcut inspect` 检查；在任务中心重试导出 |
| 字幕为空 | 索引时跳过 ASR 会导致无台词可配，重建索引或改用关键词装配 |

## 下一步

- 口播粗剪：`python -m agentcut cut <口播视频>`；
- 参考片拆解与一键模仿：`reference` / `imitate` / `auto` 命令；
- 评测与质量门：`docs/p4-05-quality-release.md`。
