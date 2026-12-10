import React from "react";
import { AbsoluteFill, Img } from "remotion";
import { assetUrl } from "./assets";
import { SANS, SERIF } from "./fonts";
import { fitText } from "./text";
import type { Timeline } from "./types";

// 视频背景（Backdrop.tsx）和封面（Cover.tsx）共用：画面铺底，标题要么已经画在图里，要么由程序叠上去

// 还没有画面时的底色
const FALLBACK_BG = "radial-gradient(ellipse at 50% 40%, #2b3048 0%, #151827 55%, #07080d 100%)";

const Picture: React.FC<{ src: string | null; position: string }> = ({ src, position }) =>
  src ? (
    <Img src={assetUrl(src)} style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: position }} />
  ) : null;

/**
 * 画面铺满。图是 AI 画的海报、里面已经有标题（titleInImage）时显示 painted（暗角等修饰），
 * 否则（自己放的图、还没出图）显示 children：压暗和程序叠上去的标题
 */
export const PosterFrame: React.FC<{
  timeline: Timeline | null;
  /** 标题画在图里时，图片裁剪的对齐位置 */
  paintedPosition?: string;
  painted?: React.ReactNode;
  children: React.ReactNode;
}> = ({ timeline, paintedPosition = "center", painted, children }) => {
  if (!timeline) {
    return <AbsoluteFill style={{ background: FALLBACK_BG }} />;
  }
  const titleInImage = Boolean(timeline.titleInImage && timeline.image);
  return (
    <AbsoluteFill style={{ background: FALLBACK_BG }}>
      <Picture src={timeline.image} position={titleInImage ? paintedPosition : "center"} />
      {titleInImage ? painted : children}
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
