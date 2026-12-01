import type { Timeline } from "../../src/types";

export type Motion = "zoomIn" | "zoomOut" | "panLeft" | "panRight" | "panUp" | "panDown";

/** storyboard.json 里的一个分镜（章节卡的 type 是 chapter） */
export type Scene = {
  id: string;
  type?: "chapter";
  kicker?: string;
  title?: string;
  hold?: number;
  visual?: string;
  prompt?: string;
  cast?: string[];
  follow?: string;
  reuse?: string;
  motion?: Motion;
  lines: string[];
};

/** storyboard.json；网页只改认识的字段，其余原样保存 */
export type Storyboard = {
  title?: string;
  subtitle?: string;
  /** 所属系列，不属于系列时没有这一项 */
  series?: string;
  aspect?: string;
  voice?: string;
  rate?: string;
  pronunciation?: Record<string, string>;
  imageStyle?: string;
  cast?: Record<string, string>;
  /** 角色名 → 人物名：同一个人物的不同造型；没写的角色，人物名就是角色名 */
  castPerson?: Record<string, string>;
  scenes: Scene[];
  [key: string]: unknown;
};

export type JobStatus = "queued" | "running" | "done" | "failed" | "cancelled";

export type Job = {
  id: string;
  episode: string;
  kind: string;
  title: string;
  status: JobStatus;
  created: number;
  started: number | null;
  finished: number | null;
  error: string;
  ahead: number;
  lineCount: number;
};

export type JobLog = Job & { lines: string[]; offset: number; truncated: boolean };

export type Stage = "script" | "draft" | "images" | "ready" | "done";

export type OutFile = { name: string; url: string; size: number; mtime: number; stale?: boolean };

export type EpisodeSummary = {
  id: string;
  title: string;
  subtitle: string;
  /** 所属系列，不属于系列时是空字符串 */
  series: string;
  stage: Stage;
  hasScript: boolean;
  hasStoryboard: boolean;
  storyboardError: string;
  draft: boolean;
  hasStyle: boolean;
  imageCount: { need: number; have: number };
  duration: number | null;
  video: OutFile | null;
  cover: OutFile | null;
  job: Job | null;
};

export type SceneImage = { url: string; prompt: string | null; model: string | null };

/** 角色表里的一个角色在系列角色库里的情况 */
export type CastInSeries = {
  /** same：库里有、外貌一样；changed：库里有、外貌改过；new：库里还没有 */
  status: "same" | "changed" | "new";
  person: string;
  /** 库里同名造型的定妆图 */
  sheet: string | null;
  /** 出图时可以直接用库里的定妆图 */
  reusable: boolean;
  /** 这一集的定妆图和库里的是同一张 */
  sheetSaved: boolean;
};

/** 一集和它所属系列的对照 */
export type EpisodeSeries = {
  name: string;
  exists: boolean;
  error: string;
  imageStyle: string;
  styleMatch: boolean;
  cast: Record<string, CastInSeries>;
};

export type EpisodeDetail = EpisodeSummary & {
  script: { name: string; text: string } | null;
  storyboard: Storyboard | null;
  sceneImages: Record<string, SceneImage>;
  castImages: Record<string, string>;
  /** 所属系列；不属于系列时是 null */
  series: EpisodeSeries | null;
  timeline: Timeline | null;
  timelineVersion: string | null;
  durations: Record<string, number>;
  /** 网页上最近一次选的新写分镜选项；没有就是 null */
  options: StoryboardOptions | null;
};

export type Ready = { llm: boolean; image: string | null; imageError: string; ffmpeg: boolean };

export type EpisodeList = { episodes: EpisodeSummary[]; ready: Ready };

export type SettingValue = { set: boolean; override: boolean; value?: string; hint?: string };

export type ModelInfo = { id: string; price: number | null; refs: number; refPrice: number; refFree: number };

export type Settings = {
  values: Record<string, SettingValue>;
  models: { bailian: ModelInfo[]; ark: ModelInfo[] };
  ready: Ready;
  /** 数据目录。custom：在 .env 里设置了 DATA_DIR；pending：.env 里改过、重启后才生效的新位置 */
  dataDir: { path: string; custom: boolean; pending: string | null };
};

export type Estimate = {
  count: number;
  ids: string[];
  sheets: string[];
  /** 直接用系列角色库里定妆图的角色 */
  reused: string[];
  /** 要画的定妆图里，有几张参考同一人物已有的定妆图 */
  sheetBases: number;
  refs: number;
  cost: number;
  priceKnown: boolean;
  provider: string;
  refsSupported: boolean;
};

/** series 为空字符串时不属于系列 */
export type StoryboardOptions = { voice: string; rate: string; aspect: string; images: number | null; series: string };

/** 系列角色库里的一个造型 */
export type SeriesLook = { person: string; look: string; note: string };

/** ok：可以直接用；none：还没有；look：按改之前的外貌画的；style：按别的画风画的 */
export type SheetState = "ok" | "none" | "look" | "style";

export type Series = {
  name: string;
  /** series.json 有问题时的说明 */
  error: string;
  imageStyle: string;
  cast: Record<string, SeriesLook & { sheet: string | null; sheetState: SheetState }>;
  episodes: { id: string; title: string }[];
};

export type SeriesList = { series: Series[] };

export class RequestError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "") {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export const request = async <T>(path: string, method = "GET", body?: unknown): Promise<T> => {
  let res: Response;
  try {
    res = await fetch(path, {
      method,
      cache: "no-store",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new RequestError("连不上网页后台：请确认运行 npm run web 的终端窗口还开着", 0);
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    throw new RequestError(data?.error ?? `请求失败（HTTP ${res.status}）`, res.status, data?.code ?? "");
  }
  return data as T;
};

export const errorText = (err: unknown) => (err instanceof Error ? err.message : String(err));

export const errorCode = (err: unknown) => (err instanceof RequestError ? err.code : "");

export const isActive = (job: Job | null | undefined) => job?.status === "queued" || job?.status === "running";

export const formatDuration = (seconds: number) => {
  const s = Math.round(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

export const formatElapsed = (seconds: number) => {
  const s = Math.max(0, Math.floor(seconds));
  return s < 60 ? `${s} 秒` : `${Math.floor(s / 60)} 分 ${s % 60} 秒`;
};

export const formatSize = (bytes: number) =>
  bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;

export const formatTime = (epochSeconds: number) =>
  new Date(epochSeconds * 1000).toLocaleString("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

/** 会读出来的字：汉字、字母、数字，不算标点、空格和 Markdown 符号 */
export const speakableChars = (text: string) => text.match(/[\p{L}\p{N}]/gu)?.length ?? 0;

/** 比较外貌设定、画风：只差空白也算一样（和后台的比较方法相同） */
export const sameText = (a?: string, b?: string) =>
  (a ?? "").split(/\s+/).filter(Boolean).join(" ") === (b ?? "").split(/\s+/).filter(Boolean).join(" ");

// 用已经做好的几集校准：+5% 语速时实际约每秒 4.5 个字（含开场和章节停顿），折算成正常语速约 4.3
const CHARS_PER_SECOND = 4.3;

/** 估算配音时长。rate 是配音语速，例如 "+5%"、"-10%" */
export const speechSeconds = (text: string, rate = "+0%") => {
  const percent = Number.parseFloat(rate) || 0;
  return speakableChars(text) / (CHARS_PER_SECOND * (1 + percent / 100));
};
