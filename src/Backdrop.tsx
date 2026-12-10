import React from "react";
import { AbsoluteFill, useVideoConfig } from "remotion";
import { PosterFrame, TitleLines } from "./Poster";
import type { StoryProps } from "./types";

// 视频背景：画面铺满，四周加暗角。画面是 AI 画的海报、里面已经有标题时原样显示，
// 否则（自己放的图、还没出图）整体压暗一点，顶部叠一行标题。
// 导出时渲染成一张图，字幕由 ffmpeg 烧在上面（scripts/render.py）；网页预览时叠上 Captions
export const Backdrop: React.FC<StoryProps> = ({ timeline }) => {
  const { width, height } = useVideoConfig();
  const unit = Math.min(width, height) / 1080;
  return (
    <PosterFrame
      timeline={timeline}
      painted={
        <AbsoluteFill
          style={{ background: "radial-gradient(ellipse 90% 75% at 50% 45%, rgba(0,0,0,0) 60%, rgba(0,0,0,0.35) 100%)" }}
        />
      }
    >
      <AbsoluteFill style={{ backgroundColor: "rgba(0,0,0,0.15)" }} />
      <AbsoluteFill
        style={{ background: "radial-gradient(ellipse 85% 70% at 50% 45%, rgba(0,0,0,0) 55%, rgba(0,0,0,0.55) 100%)" }}
      />
      {/* 顶部压暗衬托标题 */}
      <AbsoluteFill style={{ background: "linear-gradient(to bottom, rgba(0,0,0,0.45) 0%, rgba(0,0,0,0) 20%)" }} />
      <div
        style={{
          position: "absolute",
          top: height * 0.085,
          left: 0,
          right: 0,
          padding: `0 ${80 * unit}px`,
          textAlign: "center",
          color: "rgba(255,246,230,0.8)",
          textShadow: `0 ${2 * unit}px ${16 * unit}px rgba(0,0,0,0.6)`,
        }}
      >
        <TitleLines
          title={timeline?.title ?? ""}
          subtitle={timeline?.subtitle ?? ""}
          avail={width - 160 * unit}
          titleSize={{ max: 54 * unit, min: 40 * unit }}
          titleLineHeight={1.35}
          subtitleSize={{ max: 30 * unit, min: 24 * unit }}
          subtitleStyle={{ marginTop: 14 * unit, opacity: 0.75 }}
        />
      </div>
    </PosterFrame>
  );
};