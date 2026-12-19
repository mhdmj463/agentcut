# E3 口播粗剪示例

一条命令完成：词级转写 → 断句 → cut list → 粗剪 → 字幕 → 导出。

## 前置

- Concat 0.2.12（默认 `D:\Programs\Concat\concat.exe`，或设 `CONCAT_BIN`）
- 首次运行会下载 faster-whisper `base` 模型（约 150MB）

## 没有真实素材时先造夹具

```powershell
python scripts\_make_lecture.py   # 生成 .agentcut/lecture-test/lecture.mp4
```

夹具里刻意放了语气词（嗯 / 那个 / 呃）、长停顿与整句重录，
用来验证删减判断是否生效。

## 看决策，再出片

```powershell
# 断句预览
python -m agentcut segment .agentcut\lecture-test\lecture.mp4

# 建议删除区间（带理由与置信度），同时落地 JSON
python -m agentcut cutlist .agentcut\lecture-test\lecture.mp4 --json .agentcut\plans\lecture.json

# 出片（被删比例超过 40% 会中止，确认无误后加 --force）
python -m agentcut cut .agentcut\lecture-test\lecture.mp4 --style lecture --force
```

## 误删恢复

cut list 每条都有 id（c1、c2…）。把想保留的 id 传给 `--keep`：

```powershell
python -m agentcut cut .agentcut\lecture-test\lecture.mp4 --keep c3,c9 --force
```

## 两套样式

| style | 删减 | 字幕 |
|---|---|---|
| `lecture` | 停顿阈值 1.0s，保守 | 小字号白色黑边，下三分之一 |
| `vlog` | 停顿阈值 0.7s，更紧 | 大字号金色黑边，偏下居中 |

## 产物

- 工程：`C:\Users\moyu\agentcut-test\<名字>-rough-<时间>`
- 成片：工程目录下 `out.mp4`（1080p / 30fps / h264 + aac）
- 决策：`--json` 指定的文件，含 cuts / keeps / 完整粗剪 IR
