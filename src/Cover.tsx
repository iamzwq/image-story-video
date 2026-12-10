import React from "react";
import { AbsoluteFill, useVideoConfig } from "remotion";
import { PosterFrame, TitleLines } from "./Poster";
import type { StoryProps } from "./types";

// 封面。画面是 AI 画的海报（里面已经有标题）时直接用这张图：9:16 原样，3:4 和 1:1 从顶部裁，
// 海报的主体和标题都在上半部，裁完还在。其他情况：画面铺满，正中一条柔和的深色带，上面是大标题和副标题，
// 三种比例（见 Root.tsx）标题都在正中，平台裁成别的比例时也完整
export const Cover: React.FC<StoryProps> = ({ timeline }) => {
  const { width, height } = useVideoConfig();
  const unit = Math.min(width, height) / 1080;
  return (
    <PosterFrame timeline={timeline} paintedPosition="top">
      <AbsoluteFill style={{ backgroundColor: "rgba(0,0,0,0.12)" }} />
      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: "50%",
          transform: "translateY(-50%)",
          padding: `${110 * unit}px ${70 * unit}px`,
          background:
            "linear-gradient(to bottom, rgba(0,0,0,0) 0%, rgba(0,0,0,0.58) 24%, rgba(0,0,0,0.58) 76%, rgba(0,0,0,0) 100%)",
          textAlign: "center",
          color: "#fff8ec",
          textShadow: `0 ${3 * unit}px ${18 * unit}px rgba(0,0,0,0.55)`,
        }}
      >
        <TitleLines
          title={timeline?.title ?? ""}
          subtitle={timeline?.subtitle ?? ""}
          avail={width - 140 * unit}
          titleSize={{ max: 124 * unit, min: 80 * unit }}
          titleLineHeight={1.3}
          subtitleSize={{ max: 50 * unit, min: 34 * unit }}
          subtitleStyle={{ marginTop: 26 * unit, color: "rgba(255,248,236,0.82)" }}
        />
      </div>
    </PosterFrame>
  );
};