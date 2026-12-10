import { Captions, Download, FolderOpen, ImageDown, Music } from "lucide-react";
import React, { useState } from "react";
import type { EpisodeDetail } from "../api";
import { errorText, request } from "../api";
import { Button, buttonClass } from "../components/ui";
import { coverLabel } from "../constants";

const downloadUrl = (url: string, name: string) => `${url}&download=${encodeURIComponent(name)}`;

/** 下载视频、纯音频、封面和字幕的文字链接 */
export const DownloadLinks: React.FC<{ detail: EpisodeDetail }> = ({ detail }) => {
  const { video, audio, covers } = detail;
  if (!video) {
    return null;
  }
  return (
    <>
      <a className={buttonClass({ variant: "link" })} href={downloadUrl(video.url, `${detail.title}.mp4`)}>
        <Download />
        视频
      </a>
      {audio ? (
        <a className={buttonClass({ variant: "link" })} href={downloadUrl(audio.url, `${detail.title}.m4a`)}>
          <Music />
          纯音频
        </a>
      ) : null}
      {covers.map((c) => {
        const label = coverLabel(detail.id, c.name);
        return (
          <a key={c.name} className={buttonClass({ variant: "link" })} href={downloadUrl(c.url, `${detail.title}-${label}.jpg`)}>
            <ImageDown />
            {label}
          </a>
        );
      })}
      {detail.timeline ? (
        <a
          className={buttonClass({ variant: "link" })}
          href={`/episodes/${detail.id}/captions.srt?download=${encodeURIComponent(`${detail.title}.srt`)}`}
        >
          <Captions />
          字幕文件
        </a>
      ) : null}
    </>
  );
};

/** 在资源管理器里打开 out/ 并选中成片；浏览器打不开本地文件夹，所以交给后台去开 */
export const RevealButton: React.FC<{ episode: string; link?: boolean }> = ({ episode, link }) => {
  const [error, setError] = useState("");
  const reveal = async () => {
    setError("");
    try {
      await request(`/api/episodes/${episode}/reveal`, "POST");
    } catch (e) {
      setError(errorText(e));
    }
  };
  return (
    <span className="inline-flex flex-col items-start gap-1.5">
      <Button variant={link ? "link" : "primary"} onClick={reveal}>
        <FolderOpen />
        打开所在文件夹
      </Button>
      {error ? <span className="text-xs text-danger-ink">{error}</span> : null}
    </span>
  );
};
