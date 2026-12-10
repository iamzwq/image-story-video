import type { EpisodeSettings } from "../api";

/** 改网页上的设置（episode.json）：传入一个函数，按当前设置算出改好的设置 */
export type Update = (fn: (s: EpisodeSettings) => EpisodeSettings) => void;
