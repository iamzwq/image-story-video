import type { Noise, ProviderKey } from "../../src/config";
import type { Timeline } from "../../src/types";

export type Ambience = { noise: Noise; level: number } | null;

export type Pauses = { start?: number; line?: number; paragraph?: number; chapter?: number; end?: number };

/** public/episodes/<集数>/episode.json；网页只改认识的字段，其余原样保存 */
export type EpisodeSettings = {
  voice?: string;
  rate?: string;
  pauses?: Pauses;
  pronunciation?: Record<string, string>;
  ambience?: Ambience;
  imageStyle?: string;
  visual?: string;
  prompt?: string;
  /** 画进海报里的短标题；空着就不在图里写字，视频和封面上由程序叠标题 */
  posterTitle?: string;
  /** 海报标题的字体样式，例如「苍劲的金色毛笔书法字」 */
  titleStyle?: string;
  negativePrompt?: string;
  [key: string]: unknown;
};

export type JobStatus = "queued" | "running" | "done" | "failed" | "cancelled";

/** 任务种类，和 web/backend/actions.py 的 JOBS 一一对应 */
export type JobKind = "prepare" | "design" | "voice" | "image" | "render" | "make";

export type Job = {
  id: string;
  episode: string;
  kind: JobKind;
  title: string;
  status: JobStatus;
  created: number;
  started: number | null;
  finished: number | null;
  error: string;
  ahead: number;
  lineCount: number;
  /** 一键生成这样分几步的任务，现在在第几步 */
  stage: string;
  /** 一步里的进度，如合成配音 10/40 */
  progress: { label: string; done: number; total: number } | null;
};

export type JobLog = Job & { lines: string[]; offset: number; truncated: boolean };

export type Stage = "script" | "image" | "ready" | "done";

export type OutFile = { name: string; url: string; size: number; mtime: number; stale?: boolean };

export type EpisodeSummary = {
  id: string;
  title: string;
  subtitle: string;
  stage: Stage;
  hasScript: boolean;
  hasEpisode: boolean;
  episodeError: string;
  /** 已经有画面提示词 */
  prepared: boolean;
  hasImage: boolean;
  duration: number | null;
  video: OutFile | null;
  audio: OutFile | null;
  /** 导出的封面：9:16、3:4、1:1，有几张算几张 */
  covers: OutFile[];
  job: Job | null;
};

export type EpisodeDetail = EpisodeSummary & {
  script: { name: string; text: string } | null;
  episode: EpisodeSettings | null;
  /** 画面图片的网址 */
  image: string | null;
  timeline: Timeline | null;
  timelineVersion: string | null;
};

export type Ready = {
  llm: boolean;
  image: string | null;
  imagePrice: number | null;
  imageError: string;
  ffmpeg: boolean;
};

export type EpisodeList = { episodes: EpisodeSummary[]; ready: Ready };

type SettingValue = { set: boolean; override: boolean; value?: string; hint?: string };

export type ModelInfo = { id: string; price: number | null };

export type Settings = {
  values: Record<string, SettingValue>;
  models: Record<ProviderKey, ModelInfo[]>;
  ready: Ready;
  /** 数据目录。custom：在 .env 里设置了 DATA_DIR；pending：.env 里改过、重启后才生效的新位置 */
  dataDir: { path: string; custom: boolean; pending: string | null };
};

/** 新建视频时选的声音设置 */
export type SoundOptions = {
  voice: string;
  rate: string;
  ambience: Ambience;
};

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
