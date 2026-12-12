import { Audio } from "@remotion/media";
import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { assetUrl } from "./assets";
import { Backdrop } from "./Backdrop";
import { Captions } from "./components/Captions";
import { Cover } from "./Cover";
import type { StoryProps } from "./types";

// 预览用的视频：第一帧是带标题的 9:16 封面，之后是背景 + 字幕 + 音频，结尾慢慢变暗。
// 导出时由 ffmpeg 合成同样的画面（scripts/render.py）
export const StoryVideo: React.FC<StoryProps> = ({ episode, timeline }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  if (!timeline) {
    return <AbsoluteFill style={{ backgroundColor: "#000" }} />;
  }
  const fadeFrom = (timeline.duration - timeline.fadeOut) * fps;
  const dark =
    timeline.fadeOut > 0 && durationInFrames > fadeFrom
      ? interpolate(frame, [fadeFrom, durationInFrames], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
      : 0;

  return (
    <AbsoluteFill style={{ backgroundColor: "#000" }}>
      {frame === 0 ? (
        <Cover episode={episode} timeline={timeline} />
      ) : (
        <>
          <Backdrop episode={episode} timeline={timeline} />
          <Captions captions={timeline.captions} />
        </>
      )}
      <AbsoluteFill style={{ backgroundColor: "#000", opacity: dark }} />
      <Audio src={assetUrl(timeline.audio)} name="配音和氛围声" />
    </AbsoluteFill>
  );
};
