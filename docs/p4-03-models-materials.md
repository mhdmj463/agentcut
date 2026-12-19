# P4-3 模型与素材管理

> 日期：2026-12-10
> 前置：P4-2 任务持久化与重试已完成（`docs/p4-02-jobs-persistence.md`）。
> 目标：让用户能看到本机缺哪些模型、能一键下载/加载并看到进度，
> 能重建素材索引，能保存并扫描本地音乐目录。

## 1. 交付范围

| 能力 | 实现 |
|---|---|
| 模型检测 | ASR / 文本向量 / 视觉向量 / 标点四类，读取缓存目录与体积 |
| 模型加载 | `POST /api/models/{id}/ensure`，后台任务执行，首次自动下载 |
| 下载进度 | 按模型目录体积估算进度，每 1.5 秒写日志，任务面板可见 |
| 索引重建 | `POST /api/library/reindex`：镜头卡 + 文本向量 + 视觉向量 |
| 音乐目录 | 读取/保存 `settings.json`，扫描顶层音频并缓存时长/响度 |
| 前端 | 模型管理页改为可操作：下载/重新加载、重建索引、保存并扫描 |

## 2. 模型检测

| 模型 | 类型 | 缓存位置 | 判定 |
|---|---|---|---|
| faster-whisper base | ASR | `HF_HOME/hub` 或 `~/.cache/huggingface/hub` | 目录名含 `faster-whisper-base` |
| BGE-small-zh-v1.5 | 文本 | `FASTEMBED_CACHE_PATH` 或 `%TEMP%/fastembed_cache` | 目录名含 `bge-small-zh` |
| SigLIP2 base | 视觉 | 同上 | 目录名含 `siglip2` |
| CT-Transformer | 标点 | `MODELSCOPE_CACHE` 或 `~/.cache/modelscope` | `punct.model_dir()` |

状态返回 `installed / path / sizeMb / expectedMb / note`。体积统计有
5 秒缓存，避免每次刷新都递归扫描 1.5 GB 的视觉模型目录。

## 3. 下载与加载

`ensure_model(model_id)`：

1. 输出「检查 …」并把进度推到 5%；
2. 启动后台观察线程，每 1.5 秒统计模型目录体积，按
   `expectedMb` 估算进度（15%–85%）并写入任务日志；
3. 调用上游懒加载：
   - ASR：`faster_whisper.WhisperModel("base", cpu, int8)`；
   - 文本：`embed.embed_texts(["模型检测"])`；
   - 视觉：`visual._get_image_model()` + `_get_text_model()`；
   - 标点：`punct._load()`（不自动下载）；
4. 结束后重新检测，返回实际体积并把进度推到 100%。

说明：上游库不提供字节级回调，进度是体积估算；日志会显示
「已下载约 N MB」，足以判断是否在推进。

## 4. 重建索引

`reindex(settings)` 顺序执行：

1. 刷新镜头卡（景别/画质），返回更新条数；
2. 补齐缺失的文本向量（BGE），返回素材/镜头统计与错误；
3. 补齐缺失的视觉向量（SigLIP2），返回模型/镜头/向量统计；
4. 汇总素材库 media/shots/mediaSeconds。

不改动原始素材，不删除已有向量；缺失模型时按各步骤的 `error`
返回，不中断整个任务。

## 5. 音乐目录

- 配置保存在 `<素材库 home>/settings.json` 的 `musicDir`；
- 未配置时优先用已缓存曲目的共同父目录，否则 `<home>/music`；
- `POST /api/music/scan {dir}` 保存目录并刷新
  `<home>/music-library.json`（时长 + 响度）；
- CLI `auto` 未显式传 `--music-dir` 时使用该设置。

## 6. API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/models` | 模型、音乐、素材库状态 |
| POST | `/api/models/{id}/ensure` | 下载/加载模型（任务）；未知模型 404 |
| POST | `/api/library/reindex` | 重建索引（任务） |
| POST | `/api/music/scan` | 保存并扫描音乐目录（任务） |

三个任务都注册了 P4-2 的任务工厂，可在任务中心查看、取消与重试。

## 7. 前端

模型管理页：

- 模型表：状态、实际/预计体积、路径、下载并加载 / 重新加载；
- 索引维护：素材/镜头/视觉向量数量 + 重建索引；
- 音乐目录：输入框 + 保存并扫描 + 缓存数量；
- 统一任务面板展示进度、日志与结果；
- 保留 Concat/素材库运行环境与质量门说明。

## 8. 安全与边界

- 只读取本机缓存目录与用户选择的音乐目录，不上传；
- 模型下载沿用上游库的 HTTPS/镜像配置，不内置密钥；
- 模型加载在后台线程执行，失败不影响其他页面；
- 标点模型不自动下载，缺失时给出明确路径指引；
- 配置写入使用临时文件 + `os.replace`。

## 9. 关键文件

| 文件 | 作用 |
|---|---|
| `agentcut/services/models.py` | 模型检测/加载/进度、索引重建、音乐配置与扫描 |
| `agentcut/server/app.py` | `/api/models`、ensure/reindex/music 接口与任务工厂 |
| `agentcut/cli.py` | `auto` 默认使用保存的音乐目录 |
| `web/src/views/ModelsView.tsx` | 可操作模型管理页 |
| `web/src/types.ts`、`api.ts` | 模型状态类型与接口 |
| `web/src/components/JobPanel.tsx` | 中断状态文案 |

## 10. 验证

`python scripts/test_p4_models.py`：

- 静态：模型定义、检测、加载、重建、音乐接口与前端按钮；
- HTTP：模型状态（4 类、字段完整）、重建索引完成并返回统计、
  音乐扫描写入配置与缓存、文本模型加载完成、未知模型 404、
  不存在音乐目录时任务失败且原因明确；
- `npm run build`。

回归：

- `python scripts/test_p4_jobs.py` 全部通过；
- `python scripts/test_p4_home.py` 全部通过。

浏览器实测：

- 四类模型均显示「已下载」与「重新加载」；
- 点击「重建索引」后任务面板显示「完成」；
- 音乐目录区域显示目录输入框与「保存并扫描」。

## 11. 已知限制与后续

- 下载进度是目录体积估算，非字节级；大模型首次下载仍需等待；
- 标点模型不自动下载，需要用户放置或设置 `AGENTCUT_PUNC_MODEL`；
- ASR 加载会把模型读入内存，低内存机器上建议使用 tiny/small；
- 索引重建不做全量重扫素材，只补派生数据；新增素材仍需先扫描索引；
- 打包后模型目录应放到 `userData/models`，P4-4 统一迁移。
