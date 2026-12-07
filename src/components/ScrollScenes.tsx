import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, Sequence, useCurrentFrame, useVideoConfig } from "remotion";
import { assetUrl } from "../assets";
import type { ChapterScene, ImageScene, Timeline } from "../types";
import { ChapterCard } from "./ChapterCard";

// 各画面的 16:9 图片按顺序从左到右拼成一幅长卷，相邻两张重叠一段并羽化融合。
// 讲到哪一张，镜头就停在哪一张上缓慢游走（停留久时分拍推拉与轻微俯仰，避免画面静止发呆）；
// 换图时带缓动卷到下一张，中间有章节卡时在章节卡后面卷过去
const IMAGE_ASPECT = 16 / 9;
const ZOOM = 1.2; // 长卷比画面高多少：每张图比画面宽、高，停留时才有横移与纵移余量
const OVERLAP = 0.2; // 相邻两张重叠（羽化）的宽度，占一张图宽度的比例
const TRANSITION = 2.2; // 换图时卷动的秒数
const CHAPTER_FADE = 0.4;
const MAX_EXTRA_SCALE = 1.12; // 叠加在 ZOOM 上的最大额外推近倍率（总倍率 ≤1.34，2048×1152 原图仍清晰）
const LONG_STAY = 45; // 单段停留超过这个秒数时，拆成多拍柔和推拉运镜
const BEAT_SECONDS = 32; // 长停留时约每这么多秒一个运镜节拍

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const easeCubic = Easing.inOut(Easing.cubic);
const easeSin = Easing.inOut(Easing.sin);

type Strip = {
  id: string;
  image: string | null;
};

type PlacedSegment = {
  seg: ImageScene;
  stripIndex: number;
  partIndex: number;
  partCount: number;
  rangeStart: number; // 在本幅画水平余量 [0, 1] 里的起止比例
  rangeEnd: number;
};

type Key = {
  t: number;
  x: number;
  y: number;
  scale: number;
  easing?: (v: number) => number;
};

// 把相邻共享同一张图（imageFrom 指向同一幅画）的片段归到长卷的同一幅画里，不重复拼接
const buildStrips = (segments: ImageScene[]): { strips: Strip[]; placed: PlacedSegment[] } => {
  const strips: Strip[] = [];
  const groups: ImageScene[][] = [];
  for (const seg of segments) {
    const prev = strips[strips.length - 1];
    if (seg.imageFrom && prev && prev.id === seg.imageFrom) {
      groups[groups.length - 1].push(seg);
    } else {
      strips.push({ id: seg.id, image: seg.image });
      groups.push([seg]);
    }
  }
  const placed: PlacedSegment[] = [];
  groups.forEach((group, stripIndex) => {
    const durs = group.map((s) => Math.max(0.1, s.end - s.start));
    const total = durs.reduce((a, b) => a + b, 0);
    let acc = 0;
    group.forEach((seg, partIndex) => {
      const rangeStart = acc / total;
      acc += durs[partIndex];
      const rangeEnd = acc / total;
      placed.push({ seg, stripIndex, partIndex, partCount: group.length, rangeStart, rangeEnd });
    });
  });
  return { strips, placed };
};

// 镜头关键帧：每段停留按时长生成平顺的水平平移 + 推拉缩放 + 轻微纵移，换图时平滑卷到下一幅画
const cameraKeys = (
  placed: PlacedSegment[],
  stripCount: number,
  segW: number,
  viewW: number,
  maxY: number,
  duration: number,
): Key[] => {
  const step = segW * (1 - OVERLAP);
  const maxX = Math.max(0, step * Math.max(0, stripCount - 1) + segW - viewW);
  const slack = Math.max(0, segW - viewW);
  const clampX = (v: number) => Math.min(maxX, Math.max(0, v));
  const keys: Key[] = [];

  placed.forEach((item, i) => {
    const { seg, stripIndex, partIndex, rangeStart, rangeEnd } = item;
    const prev = placed[i - 1];
    const next = placed[i + 1];
    const sameAsPrev = prev !== undefined && prev.stripIndex === stripIndex;
    const sameAsNext = next !== undefined && next.stripIndex === stripIndex;
    // 上一段的结束时间就是它后面那个画面的开始时间，对不上说明中间有章节卡
    const afterChapter = prev !== undefined && seg.start - prev.seg.end > 0.3;
    const beforeChapter = next !== undefined && next.seg.start - seg.end > 0.3;
    const rawStart = i === 0 ? 0 : seg.start;
    const rawEnd = !next ? duration : beforeChapter || sameAsNext ? seg.end : next.seg.start;
    const rawDur = Math.max(0.02, rawEnd - rawStart);
    // 极短画面（< TRANSITION）按本段时长收缩过渡半宽，保证关键帧时间严格单调递增、不倒挂
    const leadPad = i === 0 || afterChapter || sameAsPrev ? 0 : Math.min(TRANSITION / 2, rawDur * 0.4);
    const tailPad = !next || beforeChapter || sameAsNext ? 0 : Math.min(TRANSITION / 2, rawDur * 0.4);
    const start = rawStart + leadPad;
    const safeEnd = Math.max(start + 0.01, rawEnd - tailPad);
    const dur = safeEnd - start;

    const stripLeft = stripIndex * step;
    const xMin = clampX(stripLeft);
    const xMax = clampX(stripLeft + slack);
    const x0 = clampX(stripLeft + slack * rangeStart);
    const x1 = clampX(stripLeft + slack * rangeEnd);
    const phase = (stripIndex + partIndex) % 2;
    const entryEase = i > 0 && !sameAsPrev ? easeCubic : easeSin;
    const prevKey = sameAsPrev && keys.length ? keys[keys.length - 1] : null;

    if (dur <= LONG_STAY) {
      // 较短停留（如 30 秒左右）：沿长卷缓慢右移 + 柔和单程微推/微拉
      const s0 = prevKey ? prevKey.scale : i > 0 ? 1.0 : phase === 0 ? 1.0 : 1.05;
      const s1 = s0 > 1.03 ? 1.0 : 1.06;
      const y0 = prevKey ? prevKey.y : 0;
      const y1 = (y0 >= 0 ? -1 : 1) * maxY * 0.25;
      keys.push({ t: start, x: x0, y: y0, scale: s0, easing: entryEase });
      keys.push({ t: safeEnd, x: x1, y: y1, scale: s1, easing: easeSin });
      return;
    }

    // 长停留（如 75–170 秒）：拆成多个约 30 秒的运镜节拍，推拉缩放与缓慢横纵游走结合，避免静态 PPT 感
    const beats = Math.min(5, Math.max(2, Math.round(dur / BEAT_SECONDS)));
    const sway = Math.min(slack * 0.28, Math.max(60, (x1 - x0) * 0.35));
    const startHigh = prevKey ? prevKey.scale > 1.05 : false;
    for (let k = 0; k <= beats; k++) {
      const p = k / beats;
      const t = start + dur * p;
      const isFirst = k === 0;
      const isLast = k === beats;
      // 缩放：在 1.0 ~ MAX_EXTRA_SCALE 之间按节拍交替推拉；同幅画续接时直接继承上一段终点，避免 1 帧硬跳
      let scale: number;
      if (isFirst) {
        scale = prevKey ? prevKey.scale : 1.0;
      } else if (isLast) {
        scale = (k % 2 === 1) !== startHigh ? 1.09 : 1.01;
      } else {
        scale = (k % 2 === 1) !== startHigh ? MAX_EXTRA_SCALE : 1.02;
      }
      // 水平：整体从 x0 推进到 x1，中间节拍叠加柔和起伏以增加视觉行程，严格限制在本幅画安全范围内
      const baseX = x0 + (x1 - x0) * p;
      const offsetX = isFirst || isLast ? 0 : (k % 2 === 1 ? 1 : -1) * (phase === 0 ? 1 : -1) * sway;
      const x = Math.min(xMax, Math.max(xMin, baseX + offsetX));
      // 垂直：在 ±maxY 范围内轻缓俯仰，同幅画续接时沿用上一段终点
      const y = isFirst
        ? prevKey
          ? prevKey.y
          : 0
        : isLast
          ? (phase === 0 ? -0.25 : 0.25) * maxY
          : ((k + phase) % 2 === 1 ? -1 : 1) * maxY;
      keys.push({
        t,
        x,
        y,
        scale,
        easing: isFirst ? entryEase : easeSin,
      });
    }
  });
  return keys;
};

const cameraAt = (keys: Key[], t: number) => {
  for (let i = 1; i < keys.length; i++) {
    if (t <= keys[i].t) {
      const a = keys[i - 1];
      const b = keys[i];
      if (b.t <= a.t) {
        return { x: b.x, y: b.y, scale: b.scale };
      }
      const opts = { ...clamp, easing: b.easing };
      return {
        x: interpolate(t, [a.t, b.t], [a.x, b.x], opts),
        y: interpolate(t, [a.t, b.t], [a.y, b.y], opts),
        scale: interpolate(t, [a.t, b.t], [a.scale, b.scale], opts),
      };
    }
  }
  const last = keys[keys.length - 1];
  return last ? { x: last.x, y: last.y, scale: last.scale } : { x: 0, y: 0, scale: 1 };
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
  const { strips, placed } = React.useMemo(() => buildStrips(segments), [segments]);
  const stripH = height * ZOOM;
  const segW = stripH * IMAGE_ASPECT;
  const step = segW * (1 - OVERLAP);
  const feather = segW * OVERLAP;
  // 留足上下余量，保证纵向位移在 scale >= 1 时绝对不会露出背景黑边
  const maxY = ((stripH - height) / 2) * 0.42;
  const keys = React.useMemo(
    () => cameraKeys(placed, strips.length, segW, width, maxY, timeline.duration),
    [placed, strips.length, segW, width, maxY, timeline.duration],
  );
  const cam = cameraAt(keys, frame / fps);
  const fade = Math.round(CHAPTER_FADE * fps);

  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      <AbsoluteFill
        style={{
          transform: `scale(${cam.scale}) translate3d(0, ${cam.y}px, 0)`,
          transformOrigin: "center center",
        }}
      >
        <div
          style={{
            position: "absolute",
            top: (height - stripH) / 2,
            left: 0,
            height: stripH,
            width: step * Math.max(0, strips.length - 1) + segW,
            transform: `translate3d(${-cam.x}px, 0, 0)`,
          }}
        >
          {strips.map((strip, i) => {
            if (!strip.image) {
              return null;
            }
            const mask = i === 0 ? undefined : `linear-gradient(to right, transparent 0px, #000 ${feather}px)`;
            return (
              <Img
                key={strip.id}
                src={assetUrl(strip.image)}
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
      </AbsoluteFill>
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
