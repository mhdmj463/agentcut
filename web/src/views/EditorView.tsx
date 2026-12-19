/**
 * P4-1 编辑器：把素材库/脚本/时间线/导出收进同一页。
 *
 * 四块内容保持挂载（用 display 切换），避免切换标签丢失时间线选区、
 * 撤销栈与未保存改动。
 */

import { useApp } from "../store";
import type { EditorTab } from "../store";
import { ExportView } from "./ExportView";
import { LibraryView } from "./LibraryView";
import { ScriptView } from "./ScriptView";
import { TimelineView } from "./TimelineView";

const TABS: { key: EditorTab; label: string; hint: string }[] = [
  { key: "library", label: "素材库", hint: "扫描与检索" },
  { key: "script", label: "脚本", hint: "解析与装配" },
  { key: "timeline", label: "时间线", hint: "多轨编辑" },
  { key: "export", label: "导出", hint: "检查与成片" },
];

export function EditorView() {
  const { editorTab, setEditorTab } = useApp();

  return (
    <div className="view editor-view">
      <div className="editor-tabs">
        {TABS.map((tab) => (
          <button
            key={tab.key}
            className={`editor-tab ${editorTab === tab.key ? "active" : ""}`}
            onClick={() => setEditorTab(tab.key)}
          >
            <span>{tab.label}</span>
            <small>{tab.hint}</small>
          </button>
        ))}
      </div>
      <div style={{ display: editorTab === "library" ? undefined : "none" }}>
        <LibraryView />
      </div>
      <div style={{ display: editorTab === "script" ? undefined : "none" }}>
        <ScriptView />
      </div>
      <div style={{ display: editorTab === "timeline" ? undefined : "none" }}>
        <TimelineView />
      </div>
      <div style={{ display: editorTab === "export" ? undefined : "none" }}>
        <ExportView />
      </div>
    </div>
  );
}
