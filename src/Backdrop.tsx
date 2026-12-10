import React from "react";
import { AbsoluteFill, Img, useVideoConfig } from "remotion";
import { assetUrl } from "./assets";
import { SANS, SERIF } from "./fonts";
import { fitText } from "./text";
import type { StoryProps } from "./types";

// 还没有画面时的底色
export const FALLBACK_BG = "radial-gradient(ellipse at 50% 40%, #2b3048 0%, #151827 55%, #07080d 100%)";

export const Picture: React.FC<{ src: string | null; position?: string }> = ({ src, position = "center" }) =>
  src ? (
    <Img src={assetUrl(src)} style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: position }} />
  ) : null;

// 视频背景：画面铺满，四周加暗角。画面是 AI 画的海报、里面已经有标题时原样显示，
// 否则（自己放的图、还没出图）整体压暗一点，顶部叠一行标题。
// 导出时渲染成一张图，字幕由 ffmpeg 烧在上面（scripts/render.py）；网页预览时叠上 Captions
export const Backdrop: React.FC<StoryProps> = ({ timeline }) => {
  const { width, height } = useVideoConfig();
  const unit = Math.min(width, height) / 1080;
  if (!timeline) {
    return <AbsoluteFill style={{ background: FALLBACK_BG }} />;
  }
  if (timeline.titleInImage && timeline.image) {
    return (
      <AbsoluteFill style={{ background: FALLBACK_BG }}>
        <Picture src={timeline.image} />
        <AbsoluteFill
          style={{ background: "radial-gradient(ellipse 90% 75% at 50% 45%, rgba(0,0,0,0) 60%, rgba(0,0,0,0.35) 100%)" }}
        />
      </AbsoluteFill>
    );
  }
  const avail = width - 160 * unit;
  return (
    <AbsoluteFill style={{ background: FALLBACK_BG }}>
      <Picture src={timeline.image} />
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
        <div
          style={{
            fontFamily: SERIF,
            fontWeight: 700,
            fontSize: fitText(timeline.title, avail, 54 * unit, 40 * unit),
            lineHeight: 1.35,
            letterSpacing: "0.06em",
            textWrap: "balance",
          }}
        >
          {timeline.title}
        </div>
        {timeline.subtitle ? (
          <div
            style={{
              marginTop: 14 * unit,
              fontFamily: SANS,
              fontWeight: 700,
              fontSize: fitText(timeline.subtitle, avail, 30 * unit, 24 * unit),
              lineHeight: 1.4,
              opacity: 0.75,
              textWrap: "balance",
            }}
          >
            {timeline.subtitle}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
