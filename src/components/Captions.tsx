import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { CONFIG } from "../config";
import { SANS } from "../fonts";
import { textWidth } from "../text";
import type { Caption } from "../types";

// 字号、最宽比例、位置都在 config/defaults.json 的 caption：导出时 ffmpeg 按同样的数值把字幕烧进画面
const { size: CAPTION_SIZE, maxWidth: CAPTION_WIDTH, y: CAPTION_Y } = CONFIG.caption;

const findActive = (captions: Caption[], t: number) => {
  let lo = 0;
  let hi = captions.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (captions[mid].start <= t) {
      found = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return found >= 0 && t < captions[found].end ? found : -1;
};

// 暖白色、柔和的深色描边，淡入出现，不跳动
export const Captions: React.FC<{ captions: Caption[] }> = ({ captions }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const index = findActive(captions, frame / fps);
  if (index < 0) {
    return null;
  }
  const caption = captions[index];
  const unit = Math.min(width, height) / 1080;
  // 一条字幕始终保持一行：字数多时自动缩小字号
  const fontSize = Math.min(CAPTION_SIZE * unit, (width * CAPTION_WIDTH) / Math.max(textWidth(caption.text), 1));
  const local = frame / fps - caption.start;

  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        top: height * CAPTION_Y,
        transform: "translateY(-50%)",
        display: "flex",
        justifyContent: "center",
      }}
    >
      <div
        style={{
          fontFamily: SANS,
          fontWeight: 700,
          fontSize,
          lineHeight: 1.45,
          letterSpacing: unit,
          color: "rgba(247,240,230,0.92)",
          whiteSpace: "nowrap",
          WebkitTextStroke: `${6 * unit}px rgba(0,0,0,0.75)`,
          paintOrder: "stroke fill",
          textShadow: `0 0 ${4 * unit}px rgba(0,0,0,0.6)`,
          opacity: interpolate(local, [0, 0.15], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
        }}
      >
        {caption.text}
      </div>
    </div>
  );
};
