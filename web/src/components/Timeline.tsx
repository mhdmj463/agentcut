import { useMemo, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";
import type { Clip, Plan, TrackRef } from "../types";
import {
  clipDuration,
  clipEnd,
  ensureClipIds,
  moveClip,
  planDuration,
  snapMove,
  snapTime,
  trimClip,
  type TrimEdge,
} from "../timeline/edit";

const LABEL_W = 92;
const PAD_RIGHT = 140;
const MIN_WIDTH = 24;

interface DragState {
  kind: "move" | TrimEdge;
  id: string;
  startX: number;
  base: Plan;
  preview: Plan;
  clip: Clip;
}

export function Timeline({
  plan,
  selectedId,
  playhead,
  pxPerSecond,
  snapEnabled,
  onSelect,
  onSeek,
  onChange,
  onCommit,
}: {
  plan: Plan;
  selectedId: string | null;
  playhead: number;
  pxPerSecond: number;
  snapEnabled: boolean;
  onSelect: (id: string) => void;
  onSeek: (time: number) => void;
  onChange: (plan: Plan, action: "trim" | "move") => void;
  onCommit: (before: Plan, after: Plan, action: "trim" | "move") => void;
}) {
  const [guide, setGuide] = useState<number | null>(null);
  const dragRef = useRef<DragState | null>(null);
  const rulerRef = useRef<HTMLDivElement | null>(null);

  const base = useMemo(() => ensureClipIds(plan), [plan]);
  const fps = base.project.fps || 30;
  const media = useMemo(
    () => new Map(base.media.map((m) => [m.id, m])),
    [base.media],
  );
  const tracks = useMemo(() => {
    const list = [...(base.tracks ?? [])].sort(
      (a, b) => (a.order ?? 0) - (b.order ?? 0),
    );
    return list.length ? list : [{ id: "v1", kind: "video" }];
  }, [base.tracks]);

  const duration = Math.max(2, planDuration(base), playhead + 0.5);
  const contentW = Math.max(360, duration * pxPerSecond + PAD_RIGHT);
  const step = tickStep(pxPerSecond);
  const ticks: number[] = [];
  for (let t = 0; t <= duration + 1e-6; t += step) ticks.push(t);

  const clampTime = (value: number) =>
    Math.min(duration, Math.max(0, value));

  const beginDrag = (
    event: ReactPointerEvent,
    kind: "move" | TrimEdge,
    clip: Clip,
  ) => {
    if (clip.locked || !clip.id) return;
    event.preventDefault();
    event.stopPropagation();
    onSelect(clip.id);
    const basePlan = ensureClipIds(plan);
    dragRef.current = {
      kind,
      id: clip.id,
      startX: event.clientX,
      base: basePlan,
      preview: basePlan,
      clip,
    };

    const move = (ev: PointerEvent) => {
      const state = dragRef.current;
      if (!state) return;
      const delta = (ev.clientX - state.startX) / pxPerSecond;
      const orig = state.clip;
      if (state.kind === "move") {
        const raw = orig.tlIn + delta;
        let start = raw;
        let mark: number | null = null;
        if (snapEnabled) {
          const snapped = snapMove(state.base, state.id, raw, { playhead, fps });
          start = snapped.start;
          mark = snapped.guide;
        }
        const next = moveClip(state.base, state.id, start);
        state.preview = next;
        if (next !== state.base) onChange(next, "move");
        setGuide(mark);
        return;
      }
      const edge = state.kind === "start" ? orig.tlIn : clipEnd(orig);
      const raw = edge + delta;
      let target = raw;
      let mark: number | null = null;
      if (snapEnabled) {
        const snapped = snapTime(state.base, raw, {
          excludeId: state.id,
          playhead,
          fps,
        });
        target = snapped.time;
        mark = snapped.guide;
      }
      const next = trimClip(state.base, state.id, state.kind, target, fps);
      state.preview = next;
      if (next !== state.base) onChange(next, "trim");
      setGuide(mark);
    };

    const finish = () => {
      const state = dragRef.current;
      if (state && state.preview !== state.base) {
        onCommit(
          state.base,
          state.preview,
          state.kind === "move" ? "move" : "trim",
        );
      }
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", finish);
      window.removeEventListener("pointercancel", finish);
      dragRef.current = null;
      setGuide(null);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", finish);
    window.addEventListener("pointercancel", finish);
  };

  const scrub = (clientX: number) => {
    const el = rulerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    onSeek(clampTime((clientX - rect.left) / pxPerSecond));
  };

  const onRulerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    scrub(event.clientX);
    const move = (ev: PointerEvent) => scrub(ev.clientX);
    const finish = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", finish);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", finish);
  };

  return (
    <div className="timeline timeline-editor">
      <div className="tl-scroller">
        <div className="tl-canvas" style={{ width: LABEL_W + contentW }}>
          <div className="tl-ruler-wrap" style={{ paddingLeft: LABEL_W }}>
            <div
              className="tl-ruler"
              ref={rulerRef}
              style={{ width: contentW }}
              onPointerDown={onRulerDown}
            >
              {ticks.map((t) => (
                <span key={t} className="tl-tick" style={{ left: t * pxPerSecond }}>
                  {fmt(t)}
                </span>
              ))}
            </div>
          </div>

          <div className="tl-tracks">
            {tracks.map((track, index) => {
              const kind = trackKind(track);
              const clips = base.clips
                .filter((c) => c.track === track.id)
                .sort((a, b) => a.tlIn - b.tlIn);
              return (
                <div className="tl-row" key={track.id}>
                  <div className="tl-label" title={track.id}>
                    <span>{trackLabel(track, index)}</span>
                    <small>{kindLabel(kind)}</small>
                  </div>
                  <div
                    className="tl-lane"
                    style={{ width: contentW }}
                    onPointerDown={(event) => {
                      if (event.target !== event.currentTarget) return;
                      const rect = event.currentTarget.getBoundingClientRect();
                      onSeek(
                        clampTime((event.clientX - rect.left) / pxPerSecond),
                      );
                    }}
                  >
                    {clips.length === 0 && (
                      <span className="tl-lane-empty">空轨道</span>
                    )}
                    {clips.map((clip, clipIndex) => {
                      const id = clip.id ?? `c${clipIndex + 1}`;
                      const dur = clipDuration(clip);
                      const selected = id === selectedId;
                      const name =
                        media.get(clip.media)?.path.split(/[\\/]/).pop() ||
                        clip.media;
                      return (
                        <div
                          key={id}
                          className={[
                            "tl-clip",
                            `kind-${kind}`,
                            selected ? "selected" : "",
                            clip.locked ? "locked" : "",
                          ].join(" ")}
                          style={{
                            left: clip.tlIn * pxPerSecond,
                            width: Math.max(MIN_WIDTH, dur * pxPerSecond),
                          }}
                          title={`${clip.origin?.text || name}\n${fmt(clip.tlIn)} → ${fmt(clipEnd(clip))}`}
                          onPointerDown={() => onSelect(id)}
                        >
                          <span
                            className="tl-handle left"
                            onPointerDown={(e) => beginDrag(e, "start", clip)}
                          />
                          <div
                            className="tl-clip-body"
                            onPointerDown={(e) => beginDrag(e, "move", clip)}
                          >
                            <span className="tl-clip-title">
                              {clip.origin?.text || name}
                            </span>
                            <span className="tl-clip-meta">
                              {clip.origin?.unit != null
                                ? `#${clip.origin.unit} · `
                                : ""}
                              {dur.toFixed(1)}s
                              {clip.locked ? " · 锁定" : ""}
                            </span>
                          </div>
                          <span
                            className="tl-handle right"
                            onPointerDown={(e) => beginDrag(e, "end", clip)}
                          />
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>

          <div
            className="tl-playhead"
            style={{ left: LABEL_W + playhead * pxPerSecond }}
          >
            <span className="tl-playhead-head" />
          </div>
          {guide != null && (
            <div
              className="tl-guide"
              style={{ left: LABEL_W + guide * pxPerSecond }}
            />
          )}
        </div>
      </div>
      <div className="timeline-foot">
        <span className="muted small">
          {base.clips.length} 段 · 总长 {fmt(planDuration(base))} · 播放头{" "}
          {fmt(playhead)}
        </span>
        <span className="legend">
          <i className="swatch" /> 画面
          <i className="swatch t1" /> 音频
          <i className="swatch t2" /> 字幕
        </span>
      </div>
    </div>
  );
}

function trackKind(track: TrackRef): string {
  return track.kind || "video";
}

function kindLabel(kind: string): string {
  if (kind === "audio") return "音频";
  if (kind === "text") return "字幕";
  if (kind === "effect") return "特效";
  return "画面";
}

function trackLabel(track: TrackRef, index: number): string {
  if (track.name) return track.name;
  const kind = trackKind(track);
  const prefix =
    kind === "audio" ? "A" : kind === "text" ? "T" : kind === "effect" ? "FX" : "V";
  return `${prefix}${index + 1}`;
}

function tickStep(pxPerSecond: number): number {
  const options = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300];
  return options.find((s) => s * pxPerSecond >= 64) ?? 600;
}

function fmt(sec: number): string {
  const s = Math.max(0, sec);
  const m = Math.floor(s / 60);
  const r = Math.floor(s - m * 60);
  return `${m}:${r.toString().padStart(2, "0")}`;
}
