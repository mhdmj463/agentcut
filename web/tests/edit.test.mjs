/**
 * P3-3 时间线编辑纯函数单测（Node 原生类型剥离，无需额外依赖）。
 *
 *   node --test web/tests/edit.test.mjs
 */

import test from "node:test";
import assert from "node:assert/strict";

import {
  clipDuration,
  clipEnd,
  deleteClip,
  ensureClipIds,
  moveClip,
  planDuration,
  setClipRange,
  snapMove,
  snapTime,
  splitClip,
  trimClip,
} from "../src/timeline/edit.ts";

function plan() {
  return {
    irVersion: "2.0",
    project: { name: "edit", fps: 30, width: 1920, height: 1080 },
    media: [
      { id: "m1", path: "a.mp4", duration: 20 },
      { id: "m2", path: "b.mp4", duration: 20 },
    ],
    tracks: [
      { id: "v1", kind: "video" },
      { id: "a1", kind: "audio" },
    ],
    clips: [
      { id: "c1", media: "m1", track: "v1", srcIn: 0, srcOut: 4, tlIn: 0, speed: 1 },
      { id: "c2", media: "m2", track: "v1", srcIn: 0, srcOut: 6, tlIn: 4, speed: 1 },
      { id: "c3", media: "m1", track: "v1", srcIn: 10, srcOut: 12, tlIn: 12, speed: 1 },
      { id: "a1", media: "m2", track: "a1", srcIn: 0, srcOut: 20, tlIn: 0, speed: 1 },
    ],
    titles: [],
    captions: [],
  };
}

test("时长与总长", () => {
  const p = plan();
  assert.equal(clipDuration(p.clips[1]), 6);
  assert.equal(clipEnd(p.clips[2]), 14);
  assert.equal(planDuration(p), 20);
  p.titles.push({ text: "标题", tlIn: 1, tlOut: 25 });
  assert.equal(planDuration(p), 25);
});

test("补 id 且不重复", () => {
  const p = plan();
  delete p.clips[0].id;
  p.clips[1].id = "c1";
  const next = ensureClipIds(p);
  assert.equal(next.clips[0].id, "c1");
  assert.notEqual(next.clips[1].id, "c1");
  assert.equal(new Set(next.clips.map((c) => c.id)).size, next.clips.length);
  assert.equal(ensureClipIds(next), next);
});

test("裁剪尾部夹在相邻片段内", () => {
  const p = plan();
  const next = trimClip(p, "c1", "end", 5, 30);
  assert.equal(next.clips[0].srcOut, 4);
  assert.equal(next.clips[0].tlIn, 0);
  assert.equal(p.clips[0].srcOut, 4);
});

test("裁剪尾部按目标时间缩短", () => {
  const p = plan();
  const next = trimClip(p, "c1", "end", 3.2, 30);
  assert.equal(next.clips[0].srcOut, 3.2);
  assert.equal(clipEnd(next.clips[0]), 3.2);
});

test("裁剪头部同时移动入点与源入点", () => {
  const p = plan();
  const next = trimClip(p, "c2", "start", 5, 30);
  const clip = next.clips[1];
  assert.equal(clip.tlIn, 5);
  assert.equal(clip.srcIn, 1);
  assert.equal(clipEnd(clip), 10);
  assert.equal(trimClip(p, "c2", "start", 4, 30), p);
});

test("锁定片段不可裁剪", () => {
  const p = plan();
  p.clips[0].locked = true;
  assert.equal(trimClip(p, "c1", "end", 2, 30), p);
});

test("拆分保持源连续与总时长", () => {
  const p = plan();
  const next = splitClip(p, "c2", 7, 30);
  assert.equal(next.clips.length, p.clips.length + 1);
  const first = next.clips.find((c) => c.id === "c2");
  const second = next.clips.find((c) => c.id === "c2-b");
  assert.ok(first && second);
  assert.equal(first.srcOut, 3);
  assert.equal(second.srcIn, 3);
  assert.equal(second.tlIn, 7);
  assert.equal(clipDuration(first) + clipDuration(second), 6);
  assert.equal(new Set(next.clips.map((c) => c.id)).size, next.clips.length);
});

test("拆分在边界外返回原 plan", () => {
  const p = plan();
  assert.equal(splitClip(p, "c2", 4, 30), p);
  assert.equal(splitClip(p, "c2", 10, 30), p);
});

test("删除与波纹删除", () => {
  const p = plan();
  const cut = deleteClip(p, "c2", false);
  assert.equal(cut.clips.length, 3);
  assert.equal(cut.clips.find((c) => c.id === "c3").tlIn, 12);

  const ripple = deleteClip(p, "c2", true);
  assert.equal(ripple.clips.find((c) => c.id === "c3").tlIn, 6);
  assert.equal(ripple.clips.find((c) => c.id === "a1").tlIn, 0);
});

test("移动片段夹在邻居之间", () => {
  const p = plan();
  const left = moveClip(p, "c3", 5);
  assert.equal(left.clips.find((c) => c.id === "c3").tlIn, 10);
  const right = moveClip(p, "c3", 15);
  assert.equal(right.clips.find((c) => c.id === "c3").tlIn, 15);
  const blocked = moveClip(p, "c1", 2);
  assert.equal(blocked.clips.find((c) => c.id === "c1").tlIn, 0);
});

test("检查器改入出点受素材与邻居限制", () => {
  const p = plan();
  const next = setClipRange(p, "c1", -2, 100, 30);
  const clip = next.clips.find((c) => c.id === "c1");
  assert.equal(clip.srcIn, 0);
  assert.equal(clip.srcOut, 4);
  const longer = setClipRange(p, "c3", 10, 30, 30);
  assert.equal(longer.clips.find((c) => c.id === "c3").srcOut, 20);
});

test("吸附到片段边缘与播放头", () => {
  const p = plan();
  const edge = snapTime(p, 4.05, { fps: 30 });
  assert.equal(edge.time, 4);
  assert.equal(edge.guide, 4);
  const head = snapTime(p, 8.03, { fps: 30, playhead: 8 });
  assert.equal(head.time, 8);
  const far = snapTime(p, 8.6, { fps: 30 });
  assert.equal(far.guide, null);
  assert.equal(far.time, 8.6);
});

test("平移吸附首尾两端", () => {
  const p = plan();
  const res = snapMove(p, "c3", 10.05, { fps: 30 });
  assert.equal(res.start, 10);
  assert.equal(res.guide, 10);
});
