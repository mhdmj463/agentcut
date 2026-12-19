/**
 * P4-1：统一的目录/文本输入弹窗。
 *
 * 桌面壳里有原生对话框时直接用 `projectDialog`；
 * 浏览器预览（无 `window.agentcut`）回退到本站弹窗，保证功能可测。
 */

import { useCallback, useState } from "react";
import type { ReactNode } from "react";
import { desktop } from "../desktop";
import type { FolderDialogMode } from "../desktop";

interface FolderRequest {
  title: string;
  value: string;
  resolve: (value: string | null) => void;
}

interface TextRequest {
  title: string;
  hint: string;
  value: string;
  resolve: (value: string | null) => void;
}

export function useFolderPicker(): {
  pick: (
    mode: FolderDialogMode,
    title: string,
    initial?: string,
  ) => Promise<string | null>;
  node: ReactNode;
} {
  const [req, setReq] = useState<FolderRequest | null>(null);

  const pick = useCallback(
    (mode: FolderDialogMode, title: string, initial = "") => {
      if (desktop?.projectDialog) return desktop.projectDialog(mode);
      return new Promise<string | null>((resolve) =>
        setReq({ title, value: initial, resolve }),
      );
    },
    [],
  );

  const close = (value: string | null) => {
    req?.resolve(value);
    setReq(null);
  };

  const node = req ? (
    <div className="modal-backdrop">
      <div className="modal">
        <h2>{req.title}</h2>
        <p className="muted small">
          桌面端会调用系统目录对话框；浏览器预览请输入绝对路径。
        </p>
        <input
          className="input mono"
          autoFocus
          value={req.value}
          placeholder="D:\\work\\demo.agentcut"
          onChange={(e) =>
            setReq((prev) => (prev ? { ...prev, value: e.target.value } : prev))
          }
          onKeyDown={(e) => {
            if (e.key === "Enter") close(req.value.trim() || null);
            if (e.key === "Escape") close(null);
          }}
          spellCheck={false}
        />
        <div className="actions">
          <button className="btn ghost" onClick={() => close(null)}>
            取消
          </button>
          <button
            className="btn primary"
            disabled={!req.value.trim()}
            onClick={() => close(req.value.trim())}
          >
            确定
          </button>
        </div>
      </div>
    </div>
  ) : null;

  return { pick, node };
}

export function useTextPrompt(): {
  ask: (title: string, initial?: string, hint?: string) => Promise<string | null>;
  node: ReactNode;
} {
  const [req, setReq] = useState<TextRequest | null>(null);

  const ask = useCallback((title: string, initial = "", hint = "") => {
    return new Promise<string | null>((resolve) =>
      setReq({ title, hint, value: initial, resolve }),
    );
  }, []);

  const close = (value: string | null) => {
    req?.resolve(value);
    setReq(null);
  };

  const node = req ? (
    <div className="modal-backdrop">
      <div className="modal">
        <h2>{req.title}</h2>
        {req.hint && <p className="muted small">{req.hint}</p>}
        <input
          className="input"
          autoFocus
          value={req.value}
          onChange={(e) =>
            setReq((prev) => (prev ? { ...prev, value: e.target.value } : prev))
          }
          onKeyDown={(e) => {
            if (e.key === "Enter") close(req.value.trim() || null);
            if (e.key === "Escape") close(null);
          }}
        />
        <div className="actions">
          <button className="btn ghost" onClick={() => close(null)}>
            取消
          </button>
          <button
            className="btn primary"
            disabled={!req.value.trim()}
            onClick={() => close(req.value.trim())}
          >
            确定
          </button>
        </div>
      </div>
    </div>
  ) : null;

  return { ask, node };
}
