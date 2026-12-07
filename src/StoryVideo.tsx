import { Audio } from "@remotion/media";
import React from "react";
import { AbsoluteFill, Sequence } from "remotion";
import { assetUrl } from "./assets";
import { Bgm } from "./components/Bgm";
import { Captions } from "./components/Captions";
import { Overlay } from "./components/Overlay";
import { TriptychScenes } from "./components/TriptychScenes";
import { Cover } from "./Cover";
import type { StoryProps } from "./types";

// 视频开头放几帧封面：1 帧观众看不到，但平台默认取第一帧当封面时就是它；改成 0 就不放
const COVER_FRAMES = 1;

export const StoryVideo: React.FC<StoryProps> = ({ episode, timeline }) => {
  if (!timeline) {
    return <AbsoluteFill style={{ backgroundColor: "#000" }} />;
  }

  return (
    <AbsoluteFill style={{ backgroundColor: "#0d0b09" }}>
      <TriptychScenes timeline={timeline} />
      <Overlay timeline={timeline} />
      <Captions captions={timeline.captions} />
      {COVER_FRAMES > 0 ? (
        <Sequence name="封面" durationInFrames={COVER_FRAMES}>
          <Cover episode={episode} timeline={timeline} />
        </Sequence>
      ) : null}
      <Audio src={assetUrl(timeline.audio)} name="配音" />
      {timeline.bgm ? <Bgm src={timeline.bgm.src} volume={timeline.bgm.volume} /> : null}
    </AbsoluteFill>
  );
};
