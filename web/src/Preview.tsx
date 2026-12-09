import { Player } from "@remotion/player";
import React, { useMemo } from "react";
import { StoryVideo } from "../../src/StoryVideo";
import type { Timeline } from "../../src/types";

// 和 Remotion 预览用的是同一个模板（src/StoryVideo.tsx）；导出时背景和封面也来自同一套组件
export const Preview: React.FC<{ episode: string; timeline: Timeline; version: string }> = ({
  episode,
  timeline,
  version,
}) => {
  // 时间线文件变了（version 变）才换新的 props，避免轮询刷新时打断播放
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const inputProps = useMemo(() => ({ episode, timeline }), [episode, version]);
  return (
    // 竖屏视频：宽度跟着侧栏，但高度不超过屏幕的 70%
    <div className="mx-auto w-full" style={{ maxWidth: `calc(70dvh * ${timeline.width} / ${timeline.height})` }}>
      <div
        className="w-full overflow-hidden rounded-base border-2 border-ink bg-black"
        style={{ aspectRatio: `${timeline.width} / ${timeline.height}` }}
      >
        <Player
          key={version}
          component={StoryVideo}
          inputProps={inputProps}
          durationInFrames={Math.max(1, Math.ceil(timeline.duration * timeline.fps))}
          fps={timeline.fps}
          compositionWidth={timeline.width}
          compositionHeight={timeline.height}
          controls
          clickToPlay
          allowFullscreen
          doubleClickToFullscreen
          style={{ width: "100%", height: "100%" }}
        />
      </div>
    </div>
  );
};
