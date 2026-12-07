import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, Sequence, useCurrentFrame, useVideoConfig } from "remotion";
import { assetUrl } from "../assets";
import type { ChapterScene, ImageScene, Timeline } from "../types";
import { ChapterCard } from "./ChapterCard";

// 每张 16:9 图是一幅三联画，从左到右画了几段场景；各张图按顺序首尾相接排成一行。
// 讲到哪段，镜头就把哪段移到屏幕正中并缓慢推近，两侧（同一张图的相邻段，或相邻图的边段）压暗；
// 中间有章节卡时，镜头在章节卡后面移过去
const ZOOM = 1.6; // 图片比画面高多少：画面里看到一张图的 1/ZOOM 宽，一段约占画面宽度的一半
const PANEL_MOVE = 1.4; // 同一张图里换段的秒数
const IMAGE_MOVE = 2.2; // 换到下一张图的秒数
const PUSH = 0.04; // 每段停留时缓慢推近的幅度
const DIM = 0.8; // 两侧压暗的程度
const CHAPTER_FADE = 0.4;

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const ease = Easing.inOut(Easing.cubic);

type Spot = { image: number; start: number; end: number; left: number; width: number };
type Cam = { x: number; left: number; width: number; push: number };
type Move = { from: number; to: number };

const mix = (a: Cam, b: Cam, k: number): Cam => ({
  x: a.x + (b.x - a.x) * k,
  left: a.left + (b.left - a.left) * k,
  width: a.width + (b.width - a.width) * k,
  push: a.push + (b.push - a.push) * k,
});

// 相邻两段之间镜头移动的时间：中间隔着章节卡就在章节卡期间移，否则以换段的时刻为中心
const moveWindow = (a: Spot, b: Spot): Move => {
  if (b.start - a.end > 0.3) {
    return { from: a.end, to: b.start };
  }
  const want = a.image === b.image ? PANEL_MOVE : IMAGE_MOVE;
  const d = Math.min(want, (a.end - a.start) * 0.6, (b.end - b.start) * 0.6);
  return { from: b.start - d / 2, to: b.start + d / 2 };
};

// 当前段以外压暗：左右各一块半透明黑色，靠近当前段的边缘渐变过渡（比超大范围的模糊阴影便宜得多）
const Dim: React.FC<{ left: number; width: number; feather: number }> = ({ left, width, feather }) => {
  const { width: frameW, height } = useVideoConfig();
  const shade = `rgba(0,0,0,${DIM})`;
  const leftW = Math.max(0, left + feather / 2);
  const rightX = Math.min(frameW, left + width - feather / 2);
  return (
    <>
      {leftW > 0 ? (
        <div
          style={{
            position: "absolute",
            left: 0,
            top: 0,
            width: leftW,
            height,
            background: `linear-gradient(to right, ${shade} calc(100% - ${feather}px), transparent)`,
          }}
        />
      ) : null}
      {rightX < frameW ? (
        <div
          style={{
            position: "absolute",
            left: rightX,
            top: 0,
            width: frameW - rightX,
            height,
            background: `linear-gradient(to left, ${shade} calc(100% - ${feather}px), transparent)`,
          }}
        />
      ) : null}
    </>
  );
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

export const TriptychScenes: React.FC<{ timeline: Timeline }> = ({ timeline }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const t = frame / fps;
  const unit = height / 1080;
  const imgH = height * ZOOM;
  const imgW = imgH * (16 / 9);
  const images = React.useMemo(
    () => timeline.scenes.filter((s): s is ImageScene => s.type === "image"),
    [timeline.scenes],
  );
  const spots = React.useMemo(
    () =>
      images.flatMap((img, k) =>
        img.panels.map((p, i) => ({
          image: k,
          start: p.start,
          end: p.end,
          left: k * imgW + (imgW / img.panels.length) * i,
          width: imgW / img.panels.length,
        })),
      ),
    [images, imgW],
  );
  const moves = React.useMemo(() => spots.slice(1).map((b, i) => moveWindow(spots[i], b)), [spots]);
  const fade = Math.round(CHAPTER_FADE * fps);

  const hold = (s: Spot, push: number): Cam => ({ x: s.left + s.width / 2 - width / 2, left: s.left, width: s.width, push });
  let cam: Cam = { x: -width, left: 0, width: 0, push: 0 };
  for (let i = 0; i < spots.length; i++) {
    const holdStart = i === 0 ? 0 : moves[i - 1].to;
    const holdEnd = i === spots.length - 1 ? timeline.duration : moves[i].from;
    if (t <= holdEnd || i === spots.length - 1) {
      if (i > 0 && t < holdStart) {
        const m = moves[i - 1];
        cam = mix(hold(spots[i - 1], PUSH), hold(spots[i], 0), ease(interpolate(t, [m.from, m.to], [0, 1], clamp)));
      } else {
        cam = hold(spots[i], interpolate(t, [holdStart, Math.max(holdStart + 0.01, holdEnd)], [0, PUSH], clamp));
      }
      break;
    }
  }

  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      <AbsoluteFill style={{ transform: `scale(${1 + cam.push})` }}>
        <div
          style={{
            position: "absolute",
            top: (height - imgH) / 2,
            left: 0,
            height: imgH,
            width: imgW * images.length,
            transform: `translateX(${-cam.x}px)`,
          }}
        >
          {images.map((img, k) =>
            // 只放镜头附近的几张图，离得远的不渲染，导出更快
            img.image && Math.abs(k * imgW + imgW / 2 - (cam.x + width / 2)) < imgW * 1.5 ? (
              <Img
                key={img.id}
                src={assetUrl(img.image)}
                style={{ position: "absolute", left: k * imgW, top: 0, width: imgW, height: imgH, objectFit: "cover" }}
              />
            ) : null,
          )}
        </div>
      </AbsoluteFill>
      {spots.length ? <Dim left={(cam.left - cam.x) * (1 + cam.push) - (width * cam.push) / 2} width={cam.width * (1 + cam.push)} feather={24 * unit} /> : null}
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
