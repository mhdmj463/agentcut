export type JobStatus =
  | "queued"
  | "running"
  | "done"
  | "failed"
  | "cancelled"
  | "interrupted";

export interface JobSnapshot {
  id: string;
  kind: string;
  status: JobStatus;
  progress: number;
  message: string;
  createdAt: number;
  startedAt: number | null;
  finishedAt: number | null;
  error: string | null;
  attempt?: number;
  retryOf?: string | null;
  retryable?: boolean;
}

export interface JobEvent {
  event: string;
  data: any;
  time: number;
}

export interface LibraryStats {
  home: string;
  db: string;
  media: number;
  shots: number;
  mediaSeconds: number;
}

export interface ModelInfo {
  id: string;
  kind: "asr" | "text" | "visual" | "punct";
  label: string;
  model: string;
  expectedMb: number;
  note: string;
  installed: boolean;
  path: string | null;
  sizeMb: number;
}

export interface ReleaseQualityStatus {
  status: "ready" | "missing" | "invalid";
  reportPath: string;
  drift: boolean;
  thresholds: {
    version: string;
    fingerprint: string;
    values: Record<string, Record<string, [string, number | null]>>;
  };
  error?: string;
  report?: {
    generatedAt: string;
    suite: {
      cases: number;
      coverage: Record<string, number>;
      gate: { ok: boolean; skipped?: string[] };
    };
    annotations: {
      mode?: "dual" | "single" | null;
      completeA: number;
      completeB?: number;
      target: number;
      targetMet: boolean;
      comparable?: number;
      caveat?: string | null;
      selfAgreement?: {
        gapHours: number | null;
        kappaMin: number | null;
        iccMin: number | null;
        ok: boolean;
      } | null;
    };
    verdict: { ok: boolean; reasons: string[] };
    thresholds: { version: string; fingerprint: string };
  };
}

export interface ModelsStatus {
  home: string;
  models: ModelInfo[];
  music: {
    dir: string;
    exists: boolean;
    cachedTracks: number;
    usableTracks: number;
    cache: string;
  };
  library: {
    media: number;
    shots: number;
    mediaSeconds: number;
    visualShots: number;
    visualVectors: number;
  };
}

export interface ShotHit {
  mediaId: number;
  shotId: number;
  path: string;
  basename: string;
  tIn: number;
  tOut: number;
  duration: number;
  keyframe: string | null;
  transcript: string | null;
  score: number;
  scores?: Record<string, number>;
  shotSize?: string | null;
  faceRatio?: number | null;
}

export interface SearchFilters {
  shotSizes: string[];
  mediaIds: number[];
  hasFace: boolean | null;
}

export interface SearchResult {
  query: string;
  mode: string;
  hits: ShotHit[];
  routes?: Record<string, number>;
  degraded?: string[];
  filters?: SearchFilters;
}

export interface FacetsResult {
  total: number;
  shotSizes: { shotSize: string; count: number }[];
  media: { mediaId: number; basename: string; shotCount: number }[];
  faces: number;
}

export interface CardsResult {
  total: number;
  sizes: { shotSize: string; count: number; avgQuality: number }[];
}

export interface ScriptUnit {
  id: number;
  paragraph: number;
  text: string;
  subject: string;
  action: string;
  scene: string;
  time: string;
  place: string;
  emotion: string;
}

export interface ScriptDoc {
  version: string;
  kind: string;
  source: string;
  project: { width: number; height: number; fps: number };
  stats: { units: number; missing: Record<string, number> };
  units: ScriptUnit[];
  out?: string;
}

export interface QueryUnit {
  unitId: number;
  text: string;
  keywords: string[];
  semanticQuery: string;
  shotSize: string;
  duration: number;
  aspect?: string;
  emotion?: string;
  scene?: string;
  reason: string;
}

export interface QueryPlan {
  version: string;
  kind: string;
  source: string;
  project: { width: number; height: number; fps: number; aspect?: string };
  defaults?: { maxCandidates: number };
  units: QueryUnit[];
  out?: string;
}

export interface Candidate {
  shotId: number;
  mediaId: number;
  path: string;
  basename: string;
  tIn: number;
  tOut: number;
  duration: number;
  keyframe: string | null;
  transcript: string | null;
  shotSize: string | null;
  total: number;
  parts: Record<string, number>;
  reason: string;
}

export interface RankedUnit {
  unitId: number;
  query: QueryUnit;
  candidates: Candidate[];
}

export interface RankReport {
  project: Record<string, any>;
  units: RankedUnit[];
  out?: string;
}

export interface MediaRef {
  id: string;
  path: string;
  duration?: number | null;
  proxy?: string | null;
}

export interface TrackRef {
  id: string;
  kind?: string;
  name?: string | null;
  order?: number | null;
  muted?: boolean;
  hidden?: boolean;
  locked?: boolean;
  volume?: number;
  opacity?: number;
}

export interface ClipOrigin {
  unit?: number;
  text?: string;
  shotId?: number;
  shotSize?: string;
  scene?: string;
  degraded?: string | null;
  reason?: string;
}

export interface Clip {
  id?: string;
  media: string;
  track: string;
  srcIn: number;
  srcOut: number;
  tlIn: number;
  speed?: number;
  origin?: ClipOrigin | null;
  locked?: boolean;
  opacity?: number;
  volume?: number;
  fadeIn?: number;
  fadeOut?: number;
  freezeFrames?: { duration: number }[];
}

export interface Title {
  id?: string;
  text: string;
  tlIn: number;
  tlOut: number;
  offsetY?: number;
}

export interface Caption {
  id?: string;
  text: string;
  tlIn: number;
  tlOut: number;
}

export interface Plan {
  irVersion?: string;
  version?: string;
  project: { name: string; fps: number; width: number; height: number };
  media: MediaRef[];
  tracks: TrackRef[];
  clips: Clip[];
  titles?: Title[];
  captions?: Caption[];
  captionStyle?: any;
  markers?: { t: number; label?: string }[];
  diff?: DiffReport;
}

export interface DiffChange {
  id: number;
  key: string;
  kind: "replace" | "trim" | "speed" | "add" | "remove";
  unitId: number | null;
  text: string;
  before: any;
  after: any;
  reason: string;
  decision: "accept" | "reject";
}

export interface DiffReport {
  version: string;
  kind: string;
  changes: DiffChange[];
  shifted: number;
  summary: {
    changes: number;
    byKind: Record<string, number>;
    shiftedOnly: number;
  };
}

export interface BuildResult {
  folder: string;
  output: string | null;
  expectedDuration: number;
  expectedFrames?: number;
  fps?: number;
  issues: string[];
  ok: boolean;
}

export interface PreflightCheck {
  id: string;
  label: string;
  status: "ok" | "warn" | "error" | "info";
  detail: string;
}

export interface PreflightResult {
  ok: boolean;
  checks: PreflightCheck[];
  folder: string;
  output: string;
  projectName: string;
  requestedName: string;
  renamed: boolean;
  width: number;
  height: number;
  fps: number;
  duration: number;
  clips: number;
  missingMedia: string[];
}

export interface ProxyResult extends BuildResult {
  width: number;
  height: number;
  duration: number;
}

export interface ProjectInfo {
  name: string;
  folder: string;
  modifiedAt: number;
  hasOutput: boolean;
  outputSize: number;
}

export interface InspectResult {
  folder: string;
  project: Record<string, any>;
  timeline: {
    id?: string;
    name?: string;
    duration?: number;
    clips: any[];
    tracks?: any[];
  };
  media: any[];
  issues: string[];
  consistent: boolean | null;
}

export interface RegenReport {
  unit: number;
  selectedBy: string;
  slot: { tlIn: number; tlOut: number; duration: number };
  before: Record<string, any>;
  after: Record<string, any>;
  shotId: number;
  basename: string;
  reason: string;
  stretched: boolean;
  timecodesUnchanged: boolean;
}

export interface ProjectSnapshot {
  name: string;
  path: string;
  savedAt: string;
  size: number;
}

export interface ProjectSummary {
  package: string;
  name: string;
  width: number;
  height: number;
  fps: number;
  duration: number;
  clips: number;
  tracks: number;
  media: number;
  quality: string | null;
  updatedAt: string | null;
  createdAt: string | null;
}

export interface ProjectRecovery {
  needsRecovery: boolean;
  lastCleanExitAt: string | null;
  sessionStartedAt?: string | null;
  latestSnapshot: ProjectSnapshot | null;
  snapshots: ProjectSnapshot[];
}

export interface ProjectOpenResult {
  package: string;
  project: Record<string, any>;
  timeline: Plan;
  ui: Record<string, any>;
  migrated: boolean;
  recovery: ProjectRecovery;
  missingMedia: { id: string; path: string; basename: string }[];
  snapshots: ProjectSnapshot[];
  summary: ProjectSummary;
}

export interface ProjectSaveResult {
  package: string;
  savedAt: string;
  snapshot: ProjectSnapshot | null;
  summary: ProjectSummary;
}

export interface ProjectRecoverResult {
  package: string;
  project: Record<string, any>;
  timeline: Plan;
  ui: Record<string, any>;
  recoveredFrom: Record<string, any>;
  summary: ProjectSummary;
}

export interface RecentProject {
  package: string;
  name: string;
  width: number;
  height: number;
  fps: number;
  duration: number;
  quality: string | null;
  updatedAt: string | null;
  openedAt: string;
  missing?: boolean;
}
