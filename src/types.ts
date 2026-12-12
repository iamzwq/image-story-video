export type Caption = {
  text: string;
  start: number;
  end: number;
};

export type Chapter = {
  title: string;
  start: number;
};

/** 由 scripts/build_episode.py 生成的 public/episodes/<集数>/timeline.json，时间单位均为秒 */
export type Timeline = {
  version: 2;
  episode: string;
  title: string;
  subtitle: string;
  width: number;
  height: number;
  fps: number;
  duration: number;
  /** 结尾画面和声音一起淡出的秒数 */
  fadeOut: number;
  /** 配音和氛围声混好的音频，public/ 下的相对路径 */
  audio: string;
  /** 画面图片，public/ 下的相对路径；还没出图时为 null */
  image: string | null;
  /** 画面图片里已经画着标题（AI 画的海报），视频播放背景不再叠顶部标题（封面仍叠完整标题） */
  titleInImage?: boolean;
  captions: Caption[];
  chapters: Chapter[];
};

export type StoryProps = {
  episode: string;
  timeline: Timeline | null;
};
