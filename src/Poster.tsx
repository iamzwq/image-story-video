import React from "react";
import { AbsoluteFill, Img } from "remotion";
import { assetUrl } from "./assets";
import { SANS, SERIF } from "./fonts";
import { fitText } from "./text";
import type { Timeline } from "./types";

// 视频背景（Backdrop.tsx）和封面（Cover.tsx）共用：画面铺底，以及程序叠上去的标题

// 还没有画面时的底色
const FALLBACK_BG = "radial-gradient(ellipse at 50% 40%, #2b3048 0%, #151827 55%, #07080d 100%)";

const Picture: React.FC<{ src: string | null }> = ({ src }) =>
  src ? <Img src={assetUrl(src)} style={{ width: "100%", height: "100%", objectFit: "cover" }} /> : null;

/**
 * 画面铺满。传入 painted 且图里已经有标题（titleInImage）时显示 painted（如视频背景只加暗角），
 * 否则显示 children（压暗和程序叠上去的完整标题；封面不传 painted，总是叠完整标题）
 */
export const PosterFrame: React.FC<{
  timeline: Timeline | null;
  painted?: React.ReactNode;
  children: React.ReactNode;
}> = ({ timeline, painted, children }) => {
  if (!timeline) {
    return <AbsoluteFill style={{ background: FALLBACK_BG }} />;
  }
  const showPainted = Boolean(painted && timeline.titleInImage && timeline.image);
  return (
    <AbsoluteFill style={{ background: FALLBACK_BG }}>
      <Picture src={timeline.image} />
      {showPainted ? painted : children}
    </AbsoluteFill>
  );
};

type Size = { max: number; min: number };

/** 程序叠上去的标题和副标题：尽量一行放下，字多时缩小或均匀折行 */
export const TitleLines: React.FC<{
  title: string;
  subtitle: string;
  /** 一行最宽多少像素 */
  avail: number;
  titleSize: Size;
  titleLineHeight: number;
  subtitleSize: Size;
  /** 副标题和标题的间距、颜色等 */
  subtitleStyle: React.CSSProperties;
}> = ({ title, subtitle, avail, titleSize, titleLineHeight, subtitleSize, subtitleStyle }) => (
  <>
    <div
      style={{
        fontFamily: SERIF,
        fontWeight: 700,
        fontSize: fitText(title, avail, titleSize.max, titleSize.min),
        lineHeight: titleLineHeight,
        letterSpacing: "0.06em",
        textWrap: "balance",
      }}
    >
      {title}
    </div>
    {subtitle ? (
      <div
        style={{
          fontFamily: SANS,
          fontWeight: 700,
          fontSize: fitText(subtitle, avail, subtitleSize.max, subtitleSize.min),
          lineHeight: 1.4,
          textWrap: "balance",
          ...subtitleStyle,
        }}
      >
        {subtitle}
      </div>
    ) : null}
  </>
);
