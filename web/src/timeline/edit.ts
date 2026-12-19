/**
 * 时间线编辑纯函数（P3-3）。
 *
 * 所有操作都返回新的 Plan，不修改入参；UI 只负责手势与渲染。
 * 约束以 IR v2 为准：片段时长 = (srcOut - srcIn) / speed，
 * 同轨片段不重叠；locked 片段不可编辑。
 */

import type { Clip, Plan } from "../types";

export const MIN_CLIP_SECONDS = 0.05;
export const SNAP_SECONDS = 0.1;
const EPS = 1e-6;

export type TrimEdge = "start" | "end";

export interface SnapOptions {
  excludeId?: string;
  playhead?: number;
  fps?: number;
  threshold?: number;
}

export interface SnapResult {
  time: number;
  guide: number | null;
}

function round(value: number): number {
  return Math.round(value * 1e6) / 1e6;
}

export function clipSpeed(clip: Clip): number {
  return clip.speed && clip.speed > 0 ? clip.speed : 1;
}

export function clipDuration(clip: Clip): number {
  const freeze = (clip.freezeFrames ?? []).reduce(
    (sum, f) => sum + (f.duration || 0),
    0,
  );
  const source = Math.max(0, clip.srcOut - clip.srcIn) / clipSpeed(clip);
  return round(source + freeze);
}

export function clipEnd(clip: Clip): number {
  return round(clip.tlIn + clipDuration(clip));
}

export function planDuration(plan: Plan): number {
  const ends: number[] = plan.clips.map(clipEnd);
  (plan.titles ?? []).forEach((t) => ends.push(t.tlOut));
  (plan.captions ?? []).forEach((c) => ends.push(c.tlOut));
  return ends.length ? round(Math.max(...ends)) : 0;
}

export function editable(clip: Clip): boolean {
  return !clip.locked && !(clip.freezeFrames?.length ?? 0);
}

export function findClip(plan: Plan, clipId: string): Clip | undefined {
  return plan.clips.find((c) => c.id === clipId);
}

/** 给缺失/重复 id 的片段补稳定 id，已完整时返回原对象。 */
export function ensureClipIds(plan: Plan): Plan {
  const used = new Set<string>();
  let changed = false;
  const clips = plan.clips.map((clip, index) => {
    if (clip.id && !used.has(clip.id)) {
      used.add(clip.id);
      return clip;
    }
    let n = index + 1;
    let id = `c${n}`;
    while (used.has(id)) {
      n += 1;
      id = `c${n}`;
    }
    used.add(id);
    changed = true;
    return { ...clip, id };
  });
  return changed ? { ...plan, clips } : plan;
}

function mediaDuration(plan: Plan, clip: Clip): number | null {
  const media = plan.media.find((m) => m.id === clip.media);
  return typeof media?.duration === "number" ? media.duration : null;
}

function neighborBounds(plan: Plan, clip: Clip): {
  prevEnd: number;
  nextStart: number;
} {
  const others = plan.clips.filter(
    (c) => c.track === clip.track && c.id !== clip.id,
  );
  const prevEnd = others
    .filter((c) => c.tlIn < clip.tlIn - EPS)
    .reduce((max, c) => Math.max(max, clipEnd(c)), 0);
  const nextStart = others
    .filter((c) => c.tlIn > clip.tlIn + EPS)
    .reduce((min, c) => Math.min(min, c.tlIn), Number.POSITIVE_INFINITY);
  return { prevEnd, nextStart };
}

function replaceClip(plan: Plan, clipId: string, next: Clip): Plan {
  return {
    ...plan,
    clips: plan.clips.map((c) => (c.id === clipId ? next : c)),
  };
}

/** 拖动片段边缘裁剪；目标越界时自动夹在相邻片段与素材范围内。 */
export function trimClip(
  plan: Plan,
  clipId: string,
  edge: TrimEdge,
  targetTl: number,
  fps = 30,
): Plan {
  const clip = findClip(plan, clipId);
  if (!clip || !editable(clip)) return plan;

  const speed = clipSpeed(clip);
  const min = Math.max(MIN_CLIP_SECONDS, 1 / Math.max(1, fps));
  const end = clipEnd(clip);
  const { prevEnd, nextStart } = neighborBounds(plan, clip);

  if (edge === "start") {
    const sourceFloor = clip.tlIn - clip.srcIn / speed;
    const low = Math.max(prevEnd, sourceFloor);
    const high = end - min;
    const start = round(Math.min(Math.max(targetTl, low), high));
    if (Math.abs(start - clip.tlIn) < EPS) return plan;
    const srcIn = round(clip.srcIn + (start - clip.tlIn) * speed);
    return replaceClip(plan, clipId, { ...clip, tlIn: start, srcIn });
  }

  const media = mediaDuration(plan, clip);
  const sourceCeil =
    media == null ? Number.POSITIVE_INFINITY : clip.tlIn + (media - clip.srcIn) / speed;
  const low = clip.tlIn + min;
  const high = Math.min(nextStart, sourceCeil);
  if (high <= clip.tlIn + EPS) return plan;
  const newEnd = round(Math.min(Math.max(targetTl, low), high));
  const srcOut = round(clip.srcIn + (newEnd - clip.tlIn) * speed);
  if (Math.abs(srcOut - clip.srcOut) < EPS) return plan;
  return replaceClip(plan, clipId, { ...clip, srcOut });
}

/** 在播放头处拆分；不在片段内部或片段不可编辑时返回原 plan。 */
export function splitClip(
  plan: Plan,
  clipId: string,
  atTl: number,
  fps = 30,
): Plan {
  const clip = findClip(plan, clipId);
  if (!clip || !editable(clip)) return plan;
  const min = Math.max(MIN_CLIP_SECONDS, 1 / Math.max(1, fps));
  const start = clip.tlIn;
  const end = clipEnd(clip);
  if (atTl <= start + min || atTl >= end - min) return plan;

  const offset = (atTl - start) * clipSpeed(clip);
  const used = new Set(plan.clips.map((c) => c.id).filter(Boolean) as string[]);
  let suffix = 1;
  let newId = `${clip.id ?? "c"}-b`;
  while (used.has(newId)) {
    suffix += 1;
    newId = `${clip.id ?? "c"}-b${suffix}`;
  }

  const first: Clip = { ...clip, srcOut: round(clip.srcIn + offset) };
  const second: Clip = {
    ...clip,
    id: newId,
    srcIn: round(clip.srcIn + offset),
    tlIn: round(atTl),
  };
  const clips: Clip[] = [];
  plan.clips.forEach((c) => {
    if (c.id !== clipId) {
      clips.push(c);
      return;
    }
    clips.push(first, second);
  });
  return { ...plan, clips };
}

/** 删除片段；ripple=true 时同轨后续片段整体左移补齐缺口。 */
export function deleteClip(
  plan: Plan,
  clipId: string,
  ripple = false,
): Plan {
  const clip = findClip(plan, clipId);
  if (!clip || clip.locked) return plan;
  const duration = clipDuration(clip);
  const end = clipEnd(clip);
  const clips = plan.clips
    .filter((c) => c.id !== clipId)
    .map((c) => {
      if (!ripple || c.track !== clip.track || c.tlIn < end - EPS) return c;
      return { ...c, tlIn: round(Math.max(0, c.tlIn - duration)) };
    });
  return { ...plan, clips };
}

/** 平移片段；夹在前后邻居之间，不允许重叠。 */
export function moveClip(plan: Plan, clipId: string, targetTl: number): Plan {
  const clip = findClip(plan, clipId);
  if (!clip || clip.locked) return plan;
  const duration = clipDuration(clip);
  const { prevEnd, nextStart } = neighborBounds(plan, clip);
  const high = nextStart - duration;
  if (high < prevEnd - EPS) return plan;
  const start = round(Math.min(Math.max(targetTl, prevEnd), Math.max(prevEnd, high)));
  if (Math.abs(start - clip.tlIn) < EPS) return plan;
  return replaceClip(plan, clipId, { ...clip, tlIn: start });
}

/** 检查器里直接改入出点；保持 tlIn 不变，并保证同轨不重叠。 */
export function setClipRange(
  plan: Plan,
  clipId: string,
  srcIn: number,
  srcOut: number,
  fps = 30,
): Plan {
  const clip = findClip(plan, clipId);
  if (!clip || clip.locked) return plan;
  const speed = clipSpeed(clip);
  const min = Math.max(MIN_CLIP_SECONDS, 1 / Math.max(1, fps));
  const { nextStart } = neighborBounds(plan, clip);
  const media = mediaDuration(plan, clip);

  let sIn = Math.max(0, Math.min(srcIn, srcOut - min));
  let sOut = Math.max(sIn + min, srcOut);
  if (media != null) sOut = Math.min(sOut, media);
  if (Number.isFinite(nextStart)) {
    sOut = Math.min(sOut, sIn + (nextStart - clip.tlIn) * speed);
  }
  if (sOut - sIn < min - EPS) return plan;
  if (Math.abs(sIn - clip.srcIn) < EPS && Math.abs(sOut - clip.srcOut) < EPS) {
    return plan;
  }
  return replaceClip(plan, clipId, {
    ...clip,
    srcIn: round(sIn),
    srcOut: round(sOut),
  });
}

/** 吸附到 0、播放头、其他片段/字幕边缘；阈值默认 max(1 帧, 0.1s)。 */
export function snapTime(
  plan: Plan,
  time: number,
  options: SnapOptions = {},
): SnapResult {
  const threshold =
    options.threshold ?? Math.max(1 / Math.max(1, options.fps ?? 30), SNAP_SECONDS);
  const candidates: number[] = [0];
  if (typeof options.playhead === "number" && Number.isFinite(options.playhead)) {
    candidates.push(options.playhead);
  }
  plan.clips.forEach((c) => {
    if (c.id === options.excludeId) return;
    candidates.push(c.tlIn, clipEnd(c));
  });
  (plan.titles ?? []).forEach((t) => candidates.push(t.tlIn, t.tlOut));
  (plan.captions ?? []).forEach((c) => candidates.push(c.tlIn, c.tlOut));

  let best: number | null = null;
  let bestDistance = threshold + EPS;
  candidates.forEach((candidate) => {
    const distance = Math.abs(candidate - time);
    if (distance < bestDistance) {
      best = candidate;
      bestDistance = distance;
    }
  });
  return best == null
    ? { time: round(time), guide: null }
    : { time: round(best), guide: round(best) };
}

/** 平移片段时同时尝试吸附首尾两端，取更近的一端。 */
export function snapMove(
  plan: Plan,
  clipId: string,
  rawStart: number,
  options: SnapOptions = {},
): { start: number; guide: number | null } {
  const clip = findClip(plan, clipId);
  if (!clip) return { start: round(rawStart), guide: null };
  const duration = clipDuration(clip);
  const head = snapTime(plan, rawStart, { ...options, excludeId: clipId });
  const tail = snapTime(plan, rawStart + duration, {
    ...options,
    excludeId: clipId,
  });
  const headDistance = head.guide == null ? Infinity : Math.abs(head.time - rawStart);
  const tailStart = tail.time - duration;
  const tailDistance = tail.guide == null ? Infinity : Math.abs(tailStart - rawStart);
  if (headDistance === Infinity && tailDistance === Infinity) {
    return { start: round(rawStart), guide: null };
  }
  if (headDistance <= tailDistance) {
    return { start: head.time, guide: head.guide };
  }
  return { start: round(tailStart), guide: tail.guide };
}
