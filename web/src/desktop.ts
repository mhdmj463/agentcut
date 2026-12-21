/**
 * 桌面壳桥接的类型声明与安全访问。
 *
 * 浏览器预览时 `window.agentcut` 不存在，所有能力都要判空；
 * preload 只暴露白名单方法（见 desktop/electron/preload.cjs）。
 */

export type FolderDialogMode =
  | "open"
  | "newParent"
  | "saveAsParent"
  | "importSource"
  /** 选单个素材文件（AI 出片的口播视频），走 openFile 而不是 openDirectory。 */
  | "mediaFile";

export interface DesktopBridge {
  token?: string;
  port?: number;
  dev?: boolean;
  platform?: string;
  info?: () => Promise<Record<string, unknown>>;
  openLogs?: () => Promise<boolean>;
  relaunchSidecar?: () => Promise<boolean>;
  openExternal?: (url: string) => Promise<boolean>;
  projectDialog?: (mode: FolderDialogMode) => Promise<string | null>;
  showInFolder?: (target: string) => Promise<boolean>;
  onMenu?: (handler: (payload: { action: string }) => void) => () => void;
  onOpenPath?: (handler: (path: string) => void) => () => void;
  consumeOpenPath?: () => Promise<string | null>;
  /** 通知主进程渲染进程已就绪，可以推送待打开路径。 */
  ready?: () => void;
  concatStatus?: () => Promise<{
    installed: boolean;
    binary: string;
    version: string;
    manifest: string;
    error: string;
  }>;
  ensureConcat?: () => Promise<{
    ok: boolean;
    installed: boolean;
    binary: string;
    version: string;
    error?: string;
  }>;
  onConcatProgress?: (
    handler: (payload: {
      phase: string;
      file?: string;
      received?: number;
      total?: number;
      progress?: number | null;
      message?: string;
    }) => void,
  ) => () => void;
}

export const desktop: DesktopBridge | undefined = (
  window as unknown as { agentcut?: DesktopBridge }
).agentcut;

export function hasNativeFolderDialog(): boolean {
  return typeof desktop?.projectDialog === "function";
}
