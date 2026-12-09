import React from "react";
import { CalculateMetadataFunction, Composition, staticFile, Still } from "remotion";
import { Backdrop } from "./Backdrop";
import { Cover } from "./Cover";
import episodeList from "./episodes.json";
import { StoryVideo } from "./StoryVideo";
import type { StoryProps, Timeline } from "./types";

// npm run voice 自动写入的集数列表；新下载的项目里是空的
const episodes = episodeList as { id: string; title: string }[];

const loadTimeline = async (episode: string, signal: AbortSignal) => {
  const res = await fetch(staticFile(`episodes/${episode}/timeline.json`), { signal, cache: "no-store" });
  if (!res.ok) {
    throw new Error(
      `读取 episodes/${episode}/timeline.json 失败：请先运行 npm run voice -- ${episode}。` +
        "预览、导出请用 npm run dev、npm run render，直接运行 npx remotion 时找不到数据目录（DATA_DIR）里的素材",
    );
  }
  return (await res.json()) as Timeline;
};

const calculateMetadata: CalculateMetadataFunction<StoryProps> = async ({ props, abortSignal }) => {
  const timeline = await loadTimeline(props.episode, abortSignal);
  return {
    durationInFrames: Math.max(1, Math.ceil(timeline.duration * timeline.fps)),
    fps: timeline.fps,
    width: timeline.width,
    height: timeline.height,
    props: { ...props, timeline },
  };
};

const withTimeline: CalculateMetadataFunction<StoryProps> = async ({ props, abortSignal }) => ({
  props: { ...props, timeline: await loadTimeline(props.episode, abortSignal) },
});

// 封面的三种比例：9:16 是主封面，3:4 给竖版缩略图，1:1 给播客、音频平台
const COVERS = [
  { id: "cover", width: 1080, height: 1920 },
  { id: "cover-3x4", width: 1080, height: 1440 },
  { id: "cover-1x1", width: 1080, height: 1080 },
];

// 每一集对应一个预览视频（如 ep001）、一张视频背景（ep001-backdrop）和三张封面，列表由 npm run voice 自动写入 src/episodes.json
export const RemotionRoot: React.FC = () => {
  return (
    <>
      {episodes.map((ep) => {
        const defaultProps = { episode: ep.id, timeline: null } as StoryProps;
        return (
          <React.Fragment key={ep.id}>
            <Composition
              id={`ep${ep.id}`}
              component={StoryVideo}
              durationInFrames={300}
              fps={24}
              width={1080}
              height={1920}
              defaultProps={defaultProps}
              calculateMetadata={calculateMetadata}
            />
            <Still
              id={`ep${ep.id}-backdrop`}
              component={Backdrop}
              width={1080}
              height={1920}
              defaultProps={defaultProps}
              calculateMetadata={withTimeline}
            />
            {COVERS.map((c) => (
              <Still
                key={c.id}
                id={`ep${ep.id}-${c.id}`}
                component={Cover}
                width={c.width}
                height={c.height}
                defaultProps={defaultProps}
                calculateMetadata={withTimeline}
              />
            ))}
          </React.Fragment>
        );
      })}
    </>
  );
};
