import type { Noise } from "../../src/config";
import { CONFIG } from "../../src/config";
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
  models: { bailian: ModelInfo[]; ark: ModelInfo[] };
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

/** 时长：1:05、1:02:03 */
export const formatDuration = (seconds: number) => {
  const s = Math.round(seconds);
  const mm = String(Math.floor(s / 60) % 60).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return s >= 3600 ? `${Math.floor(s / 3600)}:${mm}:${ss}` : `${Math.floor(s / 60)}:${ss}`;
};

export const formatElapsed = (seconds: number) => {
  const s = Math.max(0, Math.floor(seconds));
  if (s >= 3600) {
    return `${Math.floor(s / 3600)} 小时 ${Math.floor(s / 60) % 60} 分`;
  }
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

// 用已经做好的几集校准：+5% 语速时实际约每秒 4.5 个字（含开场和章节停顿），折算成正常语速约 4.3
const CHARS_PER_SECOND = 4.3;

/** 估算配音时长。rate 是配音语速，例如 "+0%"、"-10%" */
export const speechSeconds = (text: string, rate = CONFIG.voice.rate) => {
  const percent = Number.parseFloat(rate) || 0;
  return speakableChars(text) / (CHARS_PER_SECOND * (1 + percent / 100));
};
