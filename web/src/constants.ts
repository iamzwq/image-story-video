import type { Pauses, SoundOptions, Stage } from "./api";
import type { Tone } from "./components/ui";

export const VOICES = [
  { id: "zh-CN-YunxiNeural", name: "云希", note: "男声，年轻有活力，适合讲故事（默认）" },
  { id: "zh-CN-YunyangNeural", name: "云扬", note: "男声，新闻播报，适合历史、科普" },
  { id: "zh-CN-YunjianNeural", name: "云健", note: "男声，浑厚有力，适合纪录片" },
  { id: "zh-CN-XiaoxiaoNeural", name: "晓晓", note: "女声，温暖亲切，适合故事、情感" },
  { id: "zh-CN-XiaoyiNeural", name: "晓伊", note: "女声，活泼，适合童话" },
  { id: "zh-CN-YunxiaNeural", name: "云夏", note: "男童声，适合童话" },
];

export const RATES = ["-10%", "-5%", "+0%", "+5%", "+10%", "+15%", "+20%"];

export const rateLabel = (rate: string) =>
  rate === "+0%" ? "正常语速（默认）" : rate.startsWith("-") ? `${rate}（慢一点）` : rate;

export const STAGES: Record<Stage, { label: string; tone: Tone }> = {
  script: { label: "待准备", tone: "muted" },
  image: { label: "待出图", tone: "warn" },
  ready: { label: "可导出", tone: "accent" },
  done: { label: "已完成", tone: "ok" },
};

// 和 scripts/build_episode.py 的 DEFAULT_VOICE、DEFAULT_RATE 一致；新建的一集默认不加氛围声
export const DEFAULT_OPTIONS: SoundOptions = {
  voice: "zh-CN-YunxiNeural",
  rate: "+0%",
  ambience: null,
};

// 打开氛围声时的默认值，和 build_episode.py 的 DEFAULT_AMBIENCE 一致
export const DEFAULT_AMBIENCE = { noise: "brown", level: -18 } as const;

export const NOISES = [
  { value: "none", label: "不要" },
  { value: "brown", label: "棕噪" },
  { value: "pink", label: "粉噪" },
] as const;

export const NOISE_NOTE = "垫在配音下面的轻微底噪：棕噪低沉，像远处的瀑布；粉噪柔和，像细雨。由程序生成，没有版权问题";

// 氛围声比人声低多少 LU
export const LEVELS = [
  { value: -24, label: "很轻" },
  { value: -18, label: "轻" },
  { value: -12, label: "明显" },
];

// 句间、段落、章节停顿的几档预设；开头和结尾的停顿不变
export const PACES: { value: string; label: string; pauses: Required<Pauses> }[] = [
  { value: "tight", label: "紧凑", pauses: { start: 0.5, line: 0.25, paragraph: 0.45, chapter: 0.8, end: 1.5 } },
  { value: "normal", label: "标准", pauses: { start: 0.5, line: 0.35, paragraph: 0.6, chapter: 1, end: 1.5 } },
  { value: "relaxed", label: "舒缓", pauses: { start: 0.5, line: 0.6, paragraph: 1.2, chapter: 2, end: 1.5 } },
];

export const PROVIDERS = {
  ark: {
    label: "火山方舟",
    note: "Seedream，即梦、豆包同款模型",
    keyVar: "ARK_API_KEY",
    modelVar: "ARK_IMAGE_MODEL",
    urlVar: "ARK_BASE_URL",
    defaultModel: "doubao-seedream-5-5-261028",
    defaultUrl: "https://ark.cn-beijing.volces.com/api/v3",
    links: [
      { label: "开通模型", href: "https://ark.volcengine.com/region:cn-beijing/openManagement?tab=ComputerVision" },
      { label: "创建 API Key", href: "https://ark.volcengine.com/region:cn-beijing/apiKey" },
    ],
  },
  bailian: {
    label: "阿里云百炼",
    note: "千问生图、Z-Image",
    keyVar: "DASHSCOPE_API_KEY",
    modelVar: "DASHSCOPE_IMAGE_MODEL",
    urlVar: "DASHSCOPE_BASE_URL",
    defaultModel: "z-image-turbo",
    defaultUrl: "https://dashscope.aliyuncs.com",
    links: [
      { label: "百炼控制台", href: "https://bailian.console.aliyun.com/" },
      { label: "获取 API Key", href: "https://help.aliyun.com/zh/model-studio/get-api-key" },
    ],
  },
} as const;
