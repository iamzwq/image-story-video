import { Check, Copy, ListOrdered } from "lucide-react";
import React, { useState } from "react";
import type { Chapter } from "../../../src/types";
import { Button, Card, CardTitle, Hint } from "../components/ui";

/** 章节时间戳：复制到 B 站、YouTube 的简介里，播放进度条上就能按章节跳转 */
const stamp = (t: number) => {
  const s = Math.round(t);
  const mm = String(Math.floor(s / 60) % 60).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return s >= 3600 ? `${Math.floor(s / 3600)}:${mm}:${ss}` : `${mm}:${ss}`;
};

const chapterText = (chapters: Chapter[]) => {
  // 平台要求第一个时间戳是 00:00：开场前面没有章节标题时补一个「开场」
  const list = chapters[0].start > 5 ? [{ title: "开场", start: 0 }, ...chapters] : [{ ...chapters[0], start: 0 }, ...chapters.slice(1)];
  return list.map((c) => `${stamp(c.start)} ${c.title}`).join("\n");
};

export const ChaptersCard: React.FC<{ chapters: Chapter[] }> = ({ chapters }) => {
  const [copied, setCopied] = useState(false);
  const text = chapterText(chapters);
  return (
    <Card className="flex flex-col gap-3 p-4">
      <CardTitle className="mb-0">
        <ListOrdered />
        章节时间戳
      </CardTitle>
      <pre className="max-h-60 overflow-y-auto rounded-base border-2 border-ink bg-paper p-2.5 font-mono text-xs leading-relaxed">
        {text}
      </pre>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          onClick={() =>
            navigator.clipboard.writeText(text).then(() => {
              setCopied(true);
              window.setTimeout(() => setCopied(false), 1500);
            })
          }
        >
          {copied ? <Check /> : <Copy />}
          {copied ? "已复制" : "复制"}
        </Button>
        <Hint>贴到视频简介里，B 站、YouTube 的进度条上就能按章节跳转。</Hint>
      </div>
    </Card>
  );
};
