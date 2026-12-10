// 显示用的格式：时长、文件大小、时间，以及按文案字数估算配音时长
import { CONFIG } from "../../../src/config";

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
