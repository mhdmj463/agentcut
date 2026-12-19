/**
 * 时间线编辑命令栈（P3-4）。
 *
 * 每条命令保存命令前/后的 IR 快照与编辑器状态（选区、播放头），
 * apply/invert 即替换为 after/before。拖拽手势由 UI 合并成一条命令。
 * 上限默认 100 步，撤销后再编辑会清空重做栈。
 */

import type { Plan } from "../types";

export interface EditorSelection {
  selectedId: string | null;
  playhead: number;
}

export interface EditCommand {
  id: string;
  label: string;
  before: Plan;
  after: Plan;
  beforeState: EditorSelection;
  afterState: EditorSelection;
}

export interface HistoryState {
  past: EditCommand[];
  future: EditCommand[];
  limit: number;
}

export interface HistoryStep {
  history: HistoryState;
  command: EditCommand;
}

let sequence = 0;

export function emptyHistory(limit = 100): HistoryState {
  return { past: [], future: [], limit: Math.max(1, limit) };
}

export function makeCommand(
  label: string,
  before: Plan,
  after: Plan,
  beforeState: EditorSelection,
  afterState: EditorSelection,
): EditCommand {
  sequence += 1;
  return {
    id: `cmd-${sequence}`,
    label,
    before,
    after,
    beforeState,
    afterState,
  };
}

export function pushCommand(
  history: HistoryState,
  command: EditCommand,
): HistoryState {
  const past = [...history.past, command];
  if (past.length > history.limit) {
    past.splice(0, past.length - history.limit);
  }
  return { past, future: [], limit: history.limit };
}

export function undoCommand(history: HistoryState): HistoryStep | null {
  if (!history.past.length) return null;
  const command = history.past[history.past.length - 1];
  return {
    command,
    history: {
      past: history.past.slice(0, -1),
      future: [command, ...history.future],
      limit: history.limit,
    },
  };
}

export function redoCommand(history: HistoryState): HistoryStep | null {
  if (!history.future.length) return null;
  const command = history.future[0];
  return {
    command,
    history: {
      past: [...history.past, command],
      future: history.future.slice(1),
      limit: history.limit,
    },
  };
}

export function canUndo(history: HistoryState): boolean {
  return history.past.length > 0;
}

export function canRedo(history: HistoryState): boolean {
  return history.future.length > 0;
}
