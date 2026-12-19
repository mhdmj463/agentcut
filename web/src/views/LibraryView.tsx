import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { JobPanel } from "../components/JobPanel";
import { ShotCard } from "../components/ShotCard";
import { VideoPlayer } from "../components/VideoPlayer";
import { EmptyState, Field } from "../components/ui";
import { useJob } from "../hooks/useJob";
import { useApp } from "../store";
import type { CardsResult, FacetsResult, LibraryStats, ShotHit } from "../types";

const SIZE_OPTIONS = ["特写", "近景", "中景", "全景"];

export function LibraryView() {
  const { notify } = useApp();
  const [stats, setStats] = useState<LibraryStats | null>(null);
  const [cards, setCards] = useState<CardsResult | null>(null);
  const [facets, setFacets] = useState<FacetsResult | null>(null);
  const [hits, setHits] = useState<ShotHit[]>([]);
  const [query, setQuery] = useState("");
  const [semantic, setSemantic] = useState(false);
  const [sizes, setSizes] = useState<string[]>([]);
  const [faces, setFaces] = useState(false);
  const [mediaId, setMediaId] = useState("");
  const [searching, setSearching] = useState(false);
  const [source, setSource] = useState("");
  const [model, setModel] = useState("base");
  const [reindex, setReindex] = useState(false);
  const [asr, setAsr] = useState(true);
  const [selected, setSelected] = useState<ShotHit | null>(null);
  const job = useJob();

  const currentFilters = () => ({
    shotSizes: sizes,
    mediaIds: mediaId ? [Number(mediaId)] : [],
    hasFace: faces,
  });

  const refresh = useCallback(async () => {
    try {
      const [s, c, f, r] = await Promise.all([
        api.stats(),
        api.cards(),
        api.facets(),
        api.search(query, 24, semantic, currentFilters()),
      ]);
      setStats(s);
      setCards(c);
      setFacets(f);
      setHits(r.hits);
    } catch (e) {
      notify(String(e), "error");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, semantic, sizes, faces, mediaId, notify]);

  useEffect(() => {
    void refresh();
    // 只在首屏加载统计与默认列表
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const search = async () => {
    setSearching(true);
    try {
      const r = await api.search(query, 24, semantic, currentFilters());
      setHits(r.hits);
    } catch (e) {
      notify(String(e), "error");
    } finally {
      setSearching(false);
    }
  };

  const toggleSize = (s: string) => {
    setSizes((prev) =>
      prev.includes(s) ? prev.filter((x) => x !== s) : [...prev, s],
    );
  };

  // 过滤条件变化即重查，不用再点「检索」
  useEffect(() => {
    void search();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sizes, faces, mediaId]);

  const startIndex = async () => {
    if (!source.trim()) {
      notify("先填要扫描的目录或文件", "error");
      return;
    }
    try {
      const snap = await api.index({
        source: source.trim(),
        reindex,
        asr,
        asrModel: model,
        embed: true,
      });
      job.start(snap);
    } catch (e) {
      notify(String(e), "error");
    }
  };

  useEffect(() => {
    if (job.job?.status === "done") {
      notify("索引完成", "success");
      void refresh();
    }
  }, [job.job?.status, notify, refresh]);

  return (
    <div className="view library">
      <div className="stats">
        <div className="stat">
          <span>素材</span>
          <strong>{stats?.media ?? "—"}</strong>
          <small>个文件</small>
        </div>
        <div className="stat">
          <span>镜头</span>
          <strong>{stats?.shots ?? "—"}</strong>
          <small>可检索片段</small>
        </div>
        <div className="stat">
          <span>总时长</span>
          <strong>{stats ? fmtDur(stats.mediaSeconds) : "—"}</strong>
          <small>素材跨度</small>
        </div>
        <div className="stat wide">
          <span>景别分布</span>
          <div className="size-chips">
            {cards?.sizes.slice(0, 4).map((s) => (
              <span className="chip" key={s.shotSize}>
                {s.shotSize} {s.count}
              </span>
            )) || <span className="muted">尚未计算</span>}
          </div>
          <small>素材库 home</small>
          <code className="path">{stats?.home}</code>
        </div>
      </div>

      <div className="grid-2">
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>索引目录</h2>
              <p>扫描视频 → 镜头切分 → 转写 → 语义嵌入</p>
            </div>
            <span className="pill muted">长任务</span>
          </div>
          <div className="form-row">
            <Field label="素材目录 / 文件">
              <input
                className="input mono"
                value={source}
                placeholder="C:\\Users\\moyu\\Videos"
                onChange={(e) => setSource(e.target.value)}
                spellCheck={false}
              />
            </Field>
          </div>
          <div className="form-row three">
            <Field label="ASR 模型">
              <select className="input" value={model} onChange={(e) => setModel(e.target.value)}>
                <option value="tiny">tiny</option>
                <option value="base">base</option>
                <option value="small">small</option>
                <option value="medium">medium</option>
              </select>
            </Field>
            <label className="check">
              <input type="checkbox" checked={asr} onChange={(e) => setAsr(e.target.checked)} />
              语音转写
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={reindex}
                onChange={(e) => setReindex(e.target.checked)}
              />
              重新索引
            </label>
          </div>
          <div className="actions">
            <button className="btn primary" onClick={startIndex} disabled={job.busy}>
              开始索引
            </button>
            <button className="btn ghost" onClick={() => void refresh()}>
              刷新素材库
            </button>
          </div>
          <JobPanel
            title="索引进度"
            job={job.job}
            logs={job.logs}
            result={job.result}
            error={job.error}
            onCancel={job.cancel}
          />
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>镜头检索</h2>
              <p>关键词与 BGE 语义双路，缺向量时自动降级</p>
            </div>
            <span className="pill muted">{hits.length} 条</span>
          </div>
          <div className="search-row">
            <input
              className="input"
              value={query}
              placeholder="描述画面或台词，例如：林则徐 城墙"
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && void search()}
            />
            <label className="check compact">
              <input
                type="checkbox"
                checked={semantic}
                onChange={(e) => setSemantic(e.target.checked)}
              />
              语义
            </label>
            <button className="btn primary" onClick={search} disabled={searching}>
              {searching ? "检索中…" : "检索"}
            </button>
          </div>
          <div className="filter-row">
            <span className="muted">景别</span>
            {SIZE_OPTIONS.map((s) => (
              <button
                key={s}
                type="button"
                className={`chip${sizes.includes(s) ? " on" : ""}`}
                onClick={() => toggleSize(s)}
              >
                {s}
              </button>
            ))}
            <label className="check compact">
              <input
                type="checkbox"
                checked={faces}
                onChange={(e) => setFaces(e.target.checked)}
              />
              有人物
            </label>
            <select
              className="input"
              value={mediaId}
              onChange={(e) => setMediaId(e.target.value)}
            >
              <option value="">全部素材 / 场景</option>
              {(facets?.media || []).map((m) => (
                <option key={m.mediaId} value={m.mediaId}>
                  {m.basename}（{m.shotCount}）
                </option>
              ))}
            </select>
            {(sizes.length > 0 || faces || mediaId) && (
              <button
                type="button"
                className="btn ghost small"
                onClick={() => {
                  setSizes([]);
                  setFaces(false);
                  setMediaId("");
                }}
              >
                清除过滤
              </button>
            )}
          </div>
          <p className="muted small">
            空查询会列出全部镜头；过滤只收窄候选集，不改变排序相关度。
          </p>
        </section>
      </div>

      <section className="panel flush">
        <div className="panel-head">
          <div>
            <h2>镜头</h2>
            <p>按检索相关度与时长排序</p>
          </div>
        </div>
        {hits.length === 0 ? (
          <EmptyState title="没有镜头" hint="先索引一个目录，或换个关键词。" />
        ) : (
          <div className="shot-grid">
            {hits.map((h) => (
              <ShotCard key={h.shotId} shot={h} onOpen={setSelected} />
            ))}
          </div>
        )}
      </section>

      {selected && (
        <div className="modal" onClick={() => setSelected(null)}>
          <div className="modal-body" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div>
                <h3>{selected.basename}</h3>
                <p className="muted small mono">
                  shot {selected.shotId} · [{selected.tIn.toFixed(2)} ..{" "}
                  {selected.tOut.toFixed(2)}]
                </p>
              </div>
              <button className="btn ghost small" onClick={() => setSelected(null)}>
                关闭
              </button>
            </div>
            <VideoPlayer
              src={`${api.mediaUrl(selected.path)}#t=${selected.tIn}`}
              label={`源素材 @ ${selected.tIn.toFixed(2)}s`}
            />
            {selected.transcript && <p className="transcript">{selected.transcript}</p>}
          </div>
        </div>
      )}
    </div>
  );
}

function fmtDur(sec: number): string {
  if (sec < 60) return `${sec.toFixed(0)}s`;
  const m = Math.floor(sec / 60);
  return `${m}m ${(sec - m * 60).toFixed(0)}s`;
}
