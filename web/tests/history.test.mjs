/**
 * P3-4 命令栈单测。
 *
 *   node --test web/tests/history.test.mjs
 */

import test from "node:test";
import assert from "node:assert/strict";

import {
  canRedo,
  canUndo,
  emptyHistory,
  makeCommand,
  pushCommand,
  redoCommand,
  undoCommand,
} from "../src/timeline/history.ts";

function plan(tag) {
  return {
    project: { name: tag, fps: 30, width: 1920, height: 1080 },
    media: [],
    tracks: [{ id: "v1", kind: "video" }],
    clips: [{ id: "c1", media: "m1", track: "v1", srcIn: 0, srcOut: 2, tlIn: 0 }],
  };
}

const stateA = { selectedId: "c1", playhead: 1 };
const stateB = { selectedId: null, playhead: 2 };

test("空栈不能撤销或重做", () => {
  const history = emptyHistory();
  assert.equal(undoCommand(history), null);
  assert.equal(redoCommand(history), null);
  assert.equal(canUndo(history), false);
  assert.equal(canRedo(history), false);
});

test("撤销与重做恢复快照和选区", () => {
  const p0 = plan("v0");
  const p1 = plan("v1");
  const command = makeCommand("拆分片段", p0, p1, stateA, stateB);
  const pushed = pushCommand(emptyHistory(), command);
  assert.equal(canUndo(pushed), true);
  assert.equal(canRedo(pushed), false);

  const undone = undoCommand(pushed);
  assert.equal(undone.command.before, p0);
  assert.deepEqual(undone.command.beforeState, stateA);
  assert.equal(undone.history.past.length, 0);
  assert.equal(undone.history.future.length, 1);
  assert.equal(canRedo(undone.history), true);

  const redone = redoCommand(undone.history);
  assert.equal(redone.command.after, p1);
  assert.deepEqual(redone.command.afterState, stateB);
  assert.equal(redone.history.past.length, 1);
  assert.equal(redone.history.future.length, 0);
});

test("撤销后再编辑清空重做栈", () => {
  const p0 = plan("v0");
  const p1 = plan("v1");
  const p2 = plan("v2");
  let history = pushCommand(emptyHistory(), makeCommand("A", p0, p1, stateA, stateA));
  const undone = undoCommand(history);
  assert.equal(undone.history.future.length, 1);
  history = pushCommand(undone.history, makeCommand("B", p0, p2, stateA, stateB));
  assert.equal(history.past.length, 1);
  assert.equal(history.future.length, 0);
});

test("栈上限淘汰最旧命令", () => {
  let history = emptyHistory(3);
  for (let i = 1; i <= 5; i += 1) {
    history = pushCommand(
      history,
      makeCommand(`cmd-${i}`, plan(`v${i - 1}`), plan(`v${i}`), stateA, stateA),
    );
  }
  assert.equal(history.past.length, 3);
  assert.deepEqual(
    history.past.map((c) => c.label),
    ["cmd-3", "cmd-4", "cmd-5"],
  );
});

test("连续 20 步撤销与重做", () => {
  const plans = Array.from({ length: 21 }, (_, i) => plan(`v${i}`));
  let history = emptyHistory(100);
  for (let i = 1; i <= 20; i += 1) {
    history = pushCommand(
      history,
      makeCommand(`step-${i}`, plans[i - 1], plans[i], stateA, stateB),
    );
  }
  for (let i = 20; i >= 1; i -= 1) {
    const undone = undoCommand(history);
    assert.ok(undone, `第 ${i} 步撤销失败`);
    assert.equal(undone.command.before, plans[i - 1]);
    history = undone.history;
  }
  assert.equal(history.past.length, 0);
  assert.equal(history.future.length, 20);

  for (let i = 1; i <= 20; i += 1) {
    const redone = redoCommand(history);
    assert.ok(redone, `第 ${i} 步重做失败`);
    assert.equal(redone.command.after, plans[i]);
    history = redone.history;
  }
  assert.equal(history.past.length, 20);
  assert.equal(history.future.length, 0);
});
