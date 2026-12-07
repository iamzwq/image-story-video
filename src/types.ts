export type ImageScene = {
  id: string;
  type: "image";
  start: number;
  end: number;
  /** public/ 下的相对路径；还没出图时为 null，长卷上这一段留空 */
  image: string | null;
  /** 章节数多于图片张数时，指向复用的主画面 id（长卷上共享同一幅画，不重复拼接） */
  imageFrom?: string;
  visual: string;
  chapter: string | null;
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
