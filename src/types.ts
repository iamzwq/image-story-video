export type Panel = {
  start: number;
  end: number;
  visual: string;
};

export type ImageScene = {
  id: string;
  type: "image";
  start: number;
  end: number;
  /** public/ 下的相对路径；还没出图时为 null，这张图的位置留空 */
  image: string | null;
  visual: string;
  chapter: string | null;
  /** 这张三联画从左到右的各段，讲到哪段就把哪段移到屏幕正中 */
  panels: Panel[];
};

export type ChapterScene = {
  id: string;
  type: "chapter";
  start: number;
  end: number;
  kicker: string;
  title: string;
};

export type Scene = ImageScene | ChapterScene;

export type Caption = {
  text: string;
  start: number;
  end: number;
};

/** 由 scripts/build_episode.py 生成的 public/episodes/<集数>/timeline.json，时间单位均为秒 */
export type Timeline = {
  version: number;
  episode: string;
  title: string;
  subtitle: string;
  width: number;
  height: number;
  fps: number;
  duration: number;
  audio: string;
  bgm: { src: string; volume: number } | null;
  scenes: Scene[];
  captions: Caption[];
};

export type StoryProps = {
  episode: string;
  timeline: Timeline | null;
};
