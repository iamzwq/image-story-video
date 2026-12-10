import raw from "../config/defaults.json";

// config/defaults.json 是 Python 脚本、网页和视频模板共用的默认值，这里给它加上类型
export type PauseSet = { start: number; line: number; paragraph: number; chapter: number; end: number };
export type Noise = "brown" | "pink";
export type ProviderKey = "ark" | "bailian";
export type ImageProvider = {
  label: string;
  keyVar: string;
  modelVar: string;
  urlVar: string;
  baseUrl: string;
  /** 设置页列出的模型，第一个是默认模型 */
  models: string[];
};

type Config = {
  video: { width: number; height: number; fps: number };
  voice: { default: string; rate: string };
  pauses: { default: string; presets: Record<string, PauseSet> };
  ambience: { noises: Noise[]; defaultOn: { noise: Noise; level: number }; levelRange: [number, number] };
  caption: { size: number; maxWidth: number; y: number };
  covers: { id: string; width: number; height: number }[];
  poster: { imageSize: [number, number]; maxTitle: number };
  imageProviders: Record<ProviderKey, ImageProvider>;
};

export const CONFIG = raw as unknown as Config;
