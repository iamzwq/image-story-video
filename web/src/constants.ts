import type { ImageProvider, ProviderKey } from "../../src/config";
import { CONFIG } from "../../src/config";
import type { SoundOptions, Stage } from "./api";
import type { Tone } from "./components/ui";

// 默认值都在 config/defaults.json（和 Python 脚本共用），这里只放网页上显示的文字

export const VOICES = [
  { id: "zh-CN-YunxiNeural", name: "云希", note: "男声，年轻有活力，适合讲故事" },
  { id: "zh-CN-YunyangNeural", name: "云扬", note: "男声，新闻播报，适合历史、科普" },
  { id: "zh-CN-YunjianNeural", name: "云健", note: "男声，浑厚有力，适合纪录片" },
  { id: "zh-CN-XiaoxiaoNeural", name: "晓晓", note: "女声，温暖亲切，适合故事、情感" },
  { id: "zh-CN-XiaoyiNeural", name: "晓伊", note: "女声，活泼，适合童话" },
  { id: "zh-CN-YunxiaNeural", name: "云夏", note: "男童声，适合童话" },
];

export const RATES = ["-10%", "-5%", "+0%", "+5%", "+10%", "+15%", "+20%"];

export const rateLabel = (rate: string) => {
  const base = rate === "+0%" ? "正常语速" : rate.startsWith("-") ? `${rate}（慢一点）` : rate;
  return rate === CONFIG.voice.rate ? `${base}（默认）` : base;
};

export const voiceLabel = (v: (typeof VOICES)[number]) =>
  `${v.name}：${v.note}${v.id === CONFIG.voice.default ? "（默认）" : ""}`;

export const STAGES: Record<Stage, { label: string; tone: Tone }> = {
  script: { label: "待准备", tone: "muted" },
  image: { label: "待出图", tone: "warn" },
  ready: { label: "可导出", tone: "accent" },
  done: { label: "已完成", tone: "ok" },
};

// 新建的一集默认不加氛围声
export const DEFAULT_OPTIONS: SoundOptions = {
  voice: CONFIG.voice.default,
  rate: CONFIG.voice.rate,
  ambience: null,
};

// 打开氛围声时的默认值
export const DEFAULT_AMBIENCE = CONFIG.ambience.defaultOn;

const NOISE_LABELS: Record<string, string> = { brown: "棕噪", pink: "粉噪" };

export const NOISES = [
  { value: "none", label: "不要" },
  ...CONFIG.ambience.noises.map((n) => ({ value: n, label: NOISE_LABELS[n] ?? n })),
];

export const NOISE_NOTE = "垫在配音下面的轻微底噪：棕噪低沉，像远处的瀑布；粉噪柔和，像细雨。由程序生成，没有版权问题";

// 氛围声比人声低多少 LU
export const LEVELS = [
  { value: -24, label: "很轻" },
  { value: -18, label: "轻" },
  { value: -12, label: "明显" },
];

const PACE_LABELS: Record<string, string> = { tight: "紧凑", normal: "标准", relaxed: "舒缓" };

// 句间、段落、章节停顿的几档预设
export const PACES = Object.entries(CONFIG.pauses.presets).map(([value, pauses]) => ({
  value,
  label: PACE_LABELS[value] ?? value,
  pauses,
}));

export const MAX_POSTER_TITLE = CONFIG.poster.maxTitle;

const COVER_LABELS: Record<string, string> = { cover: "封面", "cover-3x4": "封面 3:4", "cover-1x1": "封面 1:1" };

/** 导出的封面文件（<集数>-<id>.jpg）显示的名字 */
export const coverLabel = (episode: string, fileName: string) => {
  const id = fileName.slice(episode.length + 1).replace(/\.jpg$/i, "");
  return COVER_LABELS[id] ?? id;
};

// 变量名、显示名、默认模型和接口地址在 config/defaults.json 的 imageProviders，这里只补上设置页的说明和链接
const PROVIDER_PAGES: Record<ProviderKey, { note: string; links: { label: string; href: string }[] }> = {
  ark: {
    note: "Seedream，即梦、豆包同款模型",
    links: [
      { label: "开通模型", href: "https://ark.volcengine.com/region:cn-beijing/openManagement?tab=ComputerVision" },
      { label: "创建 API Key", href: "https://ark.volcengine.com/region:cn-beijing/apiKey" },
    ],
  },
  bailian: {
    note: "千问生图、Z-Image",
    links: [
      { label: "百炼控制台", href: "https://bailian.console.aliyun.com/" },
      { label: "获取 API Key", href: "https://help.aliyun.com/zh/model-studio/get-api-key" },
    ],
  },
};

/** 设置页上的顺序：火山方舟在前 */
export const PROVIDER_KEYS: ProviderKey[] = ["ark", "bailian"];

const provider = (key: ProviderKey) => {
  const p: ImageProvider = CONFIG.imageProviders[key];
  return { ...p, ...PROVIDER_PAGES[key], defaultModel: p.models[0] };
};

export const PROVIDERS: Record<ProviderKey, ReturnType<typeof provider>> = { ark: provider("ark"), bailian: provider("bailian") };
