import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, Sequence, useCurrentFrame, useVideoConfig } from "remotion";
import { assetUrl } from "../assets";
import type { ChapterScene, ImageScene, Timeline } from "../types";
import { ChapterCard } from "./ChapterCard";

// 长卷模式：各画面的 16:9 图片按顺序从左到右拼成一幅长卷，相邻两张重叠一段并羽化融合。
// 讲到哪一张，镜头就停在哪一张上缓慢右移；换图时带缓动卷到下一张，中间有章节卡时在章节卡后面卷过去
const IMAGE_ASPECT = 16 / 9;
const ZOOM = 1.2; // 长卷比画面高多少：每张图比画面宽，停留时才有缓慢右移的余量
const OVERLAP = 0.2; // 相邻两张重叠（羽化）的宽度，占一张图宽度的比例
const TRANSITION = 2.2; // 换图时卷动的秒数
const CHAPTER_FADE = 0.4;

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const ease = Easing.inOut(Easing.cubic);

type Key = { t: number; x: number; eased: boolean };

// 镜头关键帧：每张图一段「停留」（从左到右缓慢平移），两段停留之间是带缓动的卷动
const cameraKeys = (segments: ImageScene[], segW: number, viewW: number, duration: number): Key[] => {
  const step = segW * (1 - OVERLAP);
  const maxX = Math.max(0, step * (segments.length - 1) + segW - viewW);
  const slack = Math.max(0, segW - viewW);
  const keys: Key[] = [];
  segments.forEach((seg, i) => {
    const prev = segments[i - 1];
    const next = segments[i + 1];
    // 上一张的结束时间就是它后面那个画面的开始时间，和这一张对不上说明中间有章节卡
    const afterChapter = prev !== undefined && seg.start - prev.end > 0.3;
    const beforeChapter = next !== undefined && next.start - seg.end > 0.3;
    const start = i === 0 ? 0 : afterChapter ? seg.start : seg.start + TRANSITION / 2;
    const end = !next ? duration : beforeChapter ? seg.end : next.start - TRANSITION / 2;
    const center = i * step + segW / 2 - viewW / 2;
    keys.push({ t: start, x: Math.min(maxX, Math.max(0, center - slack / 2)), eased: i > 0 });
    keys.push({ t: Math.max(start + 0.01, end), x: Math.min(maxX, Math.max(0, center + slack / 2)), eased: false });
  });
  return keys;
};

const cameraAt = (keys: Key[], t: number) => {
  for (let i = 1; i < keys.length; i++) {
    if (t <= keys[i].t) {
      const a = keys[i - 1];
      const b = keys[i];
      return interpolate(t, [a.t, b.t], [a.x, b.x], { ...clamp, easing: b.eased ? ease : undefined });
    }
  }
  return keys.length ? keys[keys.length - 1].x : 0;
};

const Chapter: React.FC<{ scene: ChapterScene; frames: number }> = ({ scene, frames }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const fade = Math.round(CHAPTER_FADE * fps);
  const opacity = interpolate(frame, [0, fade, frames - fade, frames], [0, 1, 1, 0], clamp);
  return (
    <AbsoluteFill style={{ opacity }}>
      <ChapterCard scene={scene} />
    </AbsoluteFill>
  );
};

export const ScrollScenes: React.FC<{ timeline: Timeline }> = ({ timeline }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const segments = React.useMemo(
    () => timeline.scenes.filter((s): s is ImageScene => s.type === "image"),
    [timeline.scenes],
  );
  const stripH = height * ZOOM;
  const segW = stripH * IMAGE_ASPECT;
  const step = segW * (1 - OVERLAP);
  const feather = segW * OVERLAP;
  const keys = React.useMemo(
    () => cameraKeys(segments, segW, width, timeline.duration),
    [segments, segW, width, timeline.duration],
  );
  const x = cameraAt(keys, frame / fps);
  const fade = Math.round(CHAPTER_FADE * fps);

  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      <div
        style={{
          position: "absolute",
          top: (height - stripH) / 2,
          left: 0,
          height: stripH,
          width: step * Math.max(0, segments.length - 1) + segW,
          transform: `translateX(${-x}px)`,
        }}
      >
        {segments.map((seg, i) => {
          if (!seg.image) {
            return null;
          }
          const mask = i === 0 ? undefined : `linear-gradient(to right, transparent 0px, #000 ${feather}px)`;
          return (
            <Img
              key={seg.id}
              src={assetUrl(seg.image)}
              style={{
                position: "absolute",
                left: i * step,
                top: 0,
                width: segW,
                height: stripH,
                objectFit: "cover",
                maskImage: mask,
                WebkitMaskImage: mask,
              }}
            />
          );
        })}
      </div>
      {timeline.scenes.map((scene) => {
        if (scene.type !== "chapter") {
          return null;
        }
        const from = Math.round(scene.start * fps);
        const frames = Math.max(1, Math.round(scene.end * fps) - from) + fade;
        return (
          <Sequence key={scene.id} name={scene.id} from={from} durationInFrames={frames}>
            <Chapter scene={scene} frames={frames} />
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
