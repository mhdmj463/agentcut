import { desktop } from "./desktop";
import type {
  BuildResult,
  CardsResult,
  DiffReport,
  InspectResult,
  JobSnapshot,
  LibraryStats,
  ModelsStatus,
  Plan,
  ReleaseQualityStatus,
  PreflightResult,
  ProjectInfo,
  ProjectOpenResult,
  ProjectRecoverResult,
  ProjectRecovery,
  ProjectSaveResult,
  RecentProject,
  ProxyResult,
  QueryPlan,
  RankReport,
  RegenReport,
  ScriptDoc,
  SearchResult,
  FacetsResult,
} from "./types";

const BASE = "/api";

const TOKEN = desktop?.token || "";

function withToken(url: string): string {
  if (!TOKEN) return url;
  const sep = url.includes("?") ? "&" : "?";
  return `${url}${sep}token=${encodeURIComponent(TOKEN)}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(TOKEN ? { "X-AgentCut-Token": TOKEN } : {}),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

const post = <T,>(path: string, body?: unknown) =>
  request<T>(path, { method: "POST", body: JSON.stringify(body ?? {}) });

export const api = {
  health: () =>
    request<{ name: string; version: string; home: string; location: string; concat: string }>(
      "/health",
    ),
  stats: () => request<LibraryStats>("/library/stats"),
  search: (
    q: string,
    n = 24,
    semantic = false,
    filters?: { shotSizes?: string[]; mediaIds?: number[]; hasFace?: boolean },
  ) => {
    const params = new URLSearchParams({
      q,
      n: String(n),
      semantic: String(semantic),
    });
    if (filters?.shotSizes?.length) params.set("shot_sizes", filters.shotSizes.join(","));
    if (filters?.mediaIds?.length) params.set("media_ids", filters.mediaIds.join(","));
    if (filters?.hasFace) params.set("has_face", "true");
    return request<SearchResult>(`/library/search?${params.toString()}`);
  },
  facets: () => request<FacetsResult>("/library/facets"),
  index: (body: {
    source: string;
    threshold?: number;
    minLen?: number;
    reindex?: boolean;
    asr?: boolean;
    asrModel?: string;
    asrLang?: string | null;
    embed?: boolean;
  }) => post<JobSnapshot>("/library/index", body),
  cards: () => request<CardsResult>("/library/cards"),
  cardsRefresh: () => post<JobSnapshot>("/library/cards/refresh"),

  parseScript: (body: { path?: string; text?: string; out?: string }) =>
    post<ScriptDoc>("/script/parse", body),
  buildQuery: (body: {
    units?: ScriptDoc;
    path?: string;
    project?: Record<string, any>;
    maxCandidates?: number;
    out?: string;
  }) => post<QueryPlan>("/script/query", body),
  rank: (body: {
    plan?: QueryPlan;
    path?: string;
    n?: number;
    top?: number;
    weights?: string;
    noSemantic?: boolean;
    out?: string;
  }) => post<RankReport>("/script/rank", body),
  assemble: (body: {
    plan?: QueryPlan;
    path?: string;
    name?: string;
    n?: number;
    weights?: string;
    noSemantic?: boolean;
    captions?: boolean;
    captionStyle?: string;
    out?: string;
    report?: string;
  }) => post<JobSnapshot>("/script/assemble", body),

  projects: (root?: string) =>
    request<{ root: string; projects: ProjectInfo[] }>(
      `/projects${root ? `?root=${encodeURIComponent(root)}` : ""}`,
    ),
  inspect: (folder: string) =>
    request<InspectResult>(`/projects/inspect?folder=${encodeURIComponent(folder)}`),
  build: (body: {
    plan?: Plan;
    path?: string;
    name?: string;
    location?: string;
    export?: boolean;
  }) => post<JobSnapshot>("/projects/build", body),
  preflight: (body: {
    plan?: Plan;
    path?: string;
    name?: string;
    location?: string;
  }) => post<PreflightResult>("/projects/preflight", body),
  doctor: () =>
    request<{
      concat: string;
      apiVersion: string;
      mcpMode: string;
      writesUnder: string[];
      tools: number;
      binary: string;
    }>("/doctor"),
  visualStats: () =>
    request<{
      model: string;
      shots: number;
      vectors: number;
      libraryShots: number;
    }>("/library/visual"),
  models: () => request<ModelsStatus>("/models"),
  qualityRelease: () =>
    request<ReleaseQualityStatus>("/quality/release"),
  ensureModel: (id: string) =>
    post<JobSnapshot>(`/models/${encodeURIComponent(id)}/ensure`),
  reindexLibrary: () => post<JobSnapshot>("/library/reindex"),
  scanMusic: (body: { dir?: string; refresh?: boolean }) =>
    post<JobSnapshot>("/music/scan", body),
  /** AI 出片：口播粗剪第一步（只分析，不改文件）。 */
  cutAnalyze: (body: {
    media: string;
    style?: string;
    asrModel?: string;
    asrLang?: string | null;
    minSilence?: number | null;
    fillers?: boolean;
    repetition?: boolean;
    keep?: string[];
    captions?: boolean;
  }) => post<JobSnapshot>("/cut/analyze", body),
  /** AI 出片：按分析结果生成工程并导出。 */
  cutRun: (body: {
    media: string;
    style?: string;
    asrModel?: string;
    asrLang?: string | null;
    minSilence?: number | null;
    fillers?: boolean;
    repetition?: boolean;
    keep?: string[];
    captions?: boolean;
    name?: string;
    location?: string;
    export?: boolean;
    maxRemove?: number;
    force?: boolean;
  }) => post<JobSnapshot>("/cut/run", body),
  exportProject: (body: {
    folder: string;
    output?: string;
    width?: number;
    height?: number;
    fps?: number;
    segmentSec?: number;
    resume?: boolean;
    workers?: number;
  }) => post<JobSnapshot>("/projects/export", body),
  proxy: (body: {
    plan?: Plan;
    path?: string;
    width?: number;
    fps?: number;
    crf?: number;
    name?: string;
    location?: string;
  }) => post<JobSnapshot>("/projects/proxy", body),
  diff: (body: { a?: Plan; aPath?: string; b?: Plan; bPath?: string; reject?: number[] }) =>
    post<DiffReport>("/projects/diff", body),
  mergeDiff: (body: {
    base?: Plan;
    basePath?: string;
    nextPlan?: Plan;
    nextPath?: string;
    reject: number[];
  }) => post<{ plan: Plan; report: DiffReport }>("/timeline/merge-diff", body),
  lock: (body: { plan: Plan; units: number[]; unlock: boolean; out?: string }) =>
    post<{ units: number[]; locked: boolean; out: string | null; document: Plan }>(
      "/projects/lock",
      body,
    ),
  regen: (body: {
    base?: Plan;
    basePath?: string;
    queryPlan?: QueryPlan;
    queryPath?: string;
    units: number[];
    shotId?: number;
    out?: string;
    reportPath?: string;
    weights?: string;
    n?: number;
    noSemantic?: boolean;
    force?: boolean;
  }) => post<{ reports: RegenReport[]; document: Plan; out: string | null }>(
    "/projects/regen",
    body,
  ),

  loadPlan: (path: string, strict = true) =>
    post<Plan>("/timeline/load", { path, strict }),
  savePlan: (plan: Plan, path: string) =>
    post<{ path: string }>("/timeline/save", { plan, path }),

  projectRecent: (limit = 12) =>
    request<{ items: RecentProject[] }>(`/project/recent?limit=${limit}`),
  projectStatus: (packagePath: string) =>
    request<ProjectRecovery>(
      `/project/status?package=${encodeURIComponent(packagePath)}`,
    ),
  projectOpen: (packagePath: string, strict = true) =>
    post<ProjectOpenResult>("/project/open", {
      package: packagePath,
      strict,
    }),
  projectImport: (body: { source: string; name?: string; parent?: string }) =>
    post<ProjectOpenResult & { importedFrom: Record<string, string> }>(
      "/project/import",
      body,
    ),
  projectRecentRemove: (packagePath: string) =>
    post<{ removed: number; items: RecentProject[] }>("/project/recent/remove", {
      package: packagePath,
    }),
  projectNew: (body: {
    parent: string;
    name?: string;
    timeline?: Plan;
    width?: number;
    height?: number;
    fps?: number;
  }) => post<ProjectOpenResult>("/project/new", body),
  projectSave: (body: {
    package: string;
    timeline: Plan;
    ui?: Record<string, any>;
    meta?: Record<string, any>;
    snapshot?: boolean;
  }) => post<ProjectSaveResult>("/project/save", body),
  projectSaveAs: (body: {
    package: string;
    targetDir: string;
    name?: string;
  }) => post<ProjectSaveResult>("/project/save-as", body),
  projectRecover: (body: {
    package: string;
    snapshot?: string;
    targetDir?: string;
  }) => post<ProjectRecoverResult>("/project/recover", body),
  projectClose: (packagePath: string) =>
    post<Record<string, any>>("/project/close", { package: packagePath }),
  projectCloseBeacon: (packagePath: string) => {
    const url = withToken(`${BASE}/project/close`);
    const body = new Blob([JSON.stringify({ package: packagePath })], {
      type: "application/json",
    });
    try {
      navigator.sendBeacon(url, body);
    } catch {
      /* 页面卸载阶段失败可忽略，崩溃恢复会兜底 */
    }
  },

  job: (id: string) => request<JobSnapshot & { result: any }>(`/jobs/${id}`),
  jobs: () => request<{ jobs: JobSnapshot[] }>("/jobs"),
  cancelJob: (id: string) => post<JobSnapshot>(`/jobs/${id}/cancel`),
  retryJob: (id: string) => post<JobSnapshot>(`/jobs/${id}/retry`),
  cleanupJobs: () =>
    post<{ removed: number; jobs: JobSnapshot[] }>("/jobs/cleanup"),

  mediaUrl: (path: string) =>
    withToken(`${BASE}/media/stream?path=${encodeURIComponent(path)}`),
  keyframeUrl: (path: string | null) =>
    path ? withToken(`${BASE}/library/keyframe?path=${encodeURIComponent(path)}`) : "",
  eventsUrl: (id: string) => withToken(`${BASE}/jobs/${id}/events`),
};

export type { BuildResult, ProxyResult };
