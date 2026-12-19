# Golden 工程

IR v2 回归样例。每个工程目录至少包含：

- `plan.json`：IR v2 规范化文档；
- `plan.v1.json`：迁移前 v1 快照（仅需要验证迁移的工程）；
- 预期结果由 `scripts/test_ir_v2.py` 校验。

## 当前已实现

| 工程 | 覆盖点 |
|---|---|
| `minimal/` | 单素材、单轨、单片段的最小 v2 工程 |
| `empty/` | 空工程（v2 允许无 media/tracks/clips） |
| `vertical-talk/` | 竖屏口播、v1 快照、origin、字幕、迁移等价 |
| `horizontal-interview/` | 横屏访谈、多视频轨、独立音频轨、标题 |
| `keyframes-transition/` | 多轨、transform、关键帧、速度曲线、转场、逐词字幕、markers、overrides |
| `masks-stabilize/` | 蒙版、防抖、非单位 transform |
| `captions-words/` | 字幕逐词时间戳、标题样式、text 轨 |
| `audio-mix/` | 音画分离轨道、音量、淡入淡出、音量关键帧 |
| `4k-proxy/` | 4K 素材、proxy、colorRange、hlg、render 参数 |
| `speed-curve/` | 变速曲线（at/speed/slope） |

## 暂缓

冻结帧暂未进入 IR 表达；需要先在 v2 增加相应字段与 Concat 映射。

## 运行

```
python scripts/test_ir_v2.py
```
