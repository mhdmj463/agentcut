# 检索结构化过滤（景别 / 素材 / 人脸）

> 2026-12-20 ｜ 对应 `scripts/test_search_filters.py`

## 1. 为什么做

关键词与语义检索只能表达「内容像什么」，表达不了「只要近景」「只要这条素材」
「只要有人物」。剪辑时撤换镜头最常见的诉求恰好是这几类硬条件，之前只能靠人
在结果里翻。

## 2. 能力边界

| 过滤项 | 取值来源 | 说明 |
|---|---|---|
| 景别 | `shots.shot_size` | 特写/近景/中景/全景，由关键帧人脸占比估计（E4-3） |
| 素材/场景 | `shots.media_id` | 一个素材文件视为一个场景；下拉显示文件名与镜头数 |
| 有人物 | `shots.face_ratio` | Haar 检测到的最大人脸面积占比，>0 即视为有人物 |

过滤**只收窄候选集，不参与排序打分**：景别不改变语义相关度，避免为了过
滤把本来最贴合的镜头挤掉。

## 3. 实现要点

- **新列**：`shots.face_ratio REAL`。`db.connect()` 里的 `_migrate` 对老库
  自动 `ALTER TABLE` 补齐，不需要重建索引；`cards.refresh()` 重算时写入。
- **统一过滤对象**：`agentcut/library/search.py` 的 `Filters`（冻结
  dataclass）负责归一化与生成 SQL 片段，四条检索路径共用：
  - `keyword_search`（关键词 LIKE）
  - `embedding_search`（BGE 文本向量）
  - `visual.search`（SigLIP2 视觉向量）
  - `retrieval.retrieve` 的 auto/text/fusion 各分支
- **命中结果带元数据**：`ShotHit` 新增 `shot_size`、`face_ratio`，接口返回
  `shotSize`/`faceRatio`，镜头卡上直接显示景别。
- **facets**：`/api/library/facets` 返回景别分布、素材列表、有人脸镜头数，
  供前端下拉与统计；CLI `cards` 命令也会打印素材 id。

## 4. 使用方式

CLI：

```powershell
python -m agentcut cards                          # 看素材 id 与人脸统计
python -m agentcut search "城墙" --shot-size 近景,全景
python -m agentcut search "" --media 2 --faces --n 30
```

HTTP：

```
GET /api/library/search?q=&shot_sizes=近景,全景&media_ids=2&has_face=true
GET /api/library/facets
```

前端素材库：景别 chips 可多选，勾「有人物」，素材下拉选场景；改动即重查，
「清除过滤」一键复位。

## 5. 已知局限

- 景别来自 Haar 规则法：无人脸的特写（手、道具）会判成全景，这是不解码视频
  换来的代价；要更准就得上人脸/主体检测模型，不在本批范围。
- 「人物」只回答「有没有脸」，不做身份聚类，因此没有「按某个人物过滤」。
- 素材即场景是工程上的近似；真正的场景分组需要跨素材的语义聚类，留到后续。

## 6. 回归覆盖

`python scripts/test_search_filters.py`：Filters 归一化、四条路径过滤、
服务层序列化与 facets、HTTP/前端/CLI 接线、老库迁移补列。
