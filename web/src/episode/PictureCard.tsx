import { ImageDown, ImageOff, ImagePlus, RefreshCw } from "lucide-react";
import React from "react";
import type { EpisodeDetail, EpisodeSettings } from "../api";
import { Button, Card, CardTitle, Field, Hint, Input, Textarea } from "../components/ui";
import { MAX_POSTER_TITLE } from "../constants";
import type { Update } from "./types";

/** 改了这些就要重画才会用上 */
export const pictureFieldsChanged = (a: EpisodeSettings, b: EpisodeSettings | null) =>
  (["prompt", "imageStyle", "posterTitle", "titleStyle"] as const).some((k) => (a[k] ?? "") !== (b?.[k] ?? ""));

/** 画面（封面海报）：图片 + 标题、画面说明、画面描述、画风 */
export const PictureCard: React.FC<{
  detail: EpisodeDetail;
  draft: EpisodeSettings;
  locked: boolean;
  jobsBlocked: boolean;
  canDraw: boolean;
  onUpdate: Update;
  onDraw: () => void;
  onZoom: (url: string) => void;
}> = ({ detail, draft, locked, jobsBlocked, canDraw, onUpdate, onDraw, onZoom }) => {
  const changed = detail.hasImage && pictureFieldsChanged(draft, detail.episode);
  return (
    <Card className="flex flex-col gap-4">
      <CardTitle className="mb-0">
        <ImageDown />
        画面
      </CardTitle>
      <div className="grid gap-4 sm:grid-cols-[150px_minmax(0,1fr)]">
        <div className="flex flex-col gap-2.5">
          <button
            type="button"
            className="aspect-[9/16] w-full cursor-zoom-in overflow-hidden rounded-base border-2 border-ink bg-[repeating-linear-gradient(135deg,var(--color-paper)_0_10px,var(--color-paper-deep)_10px_20px)] text-xs font-semibold text-muted disabled:cursor-default max-sm:w-32"
            disabled={!detail.image}
            onClick={() => detail.image && onZoom(detail.image)}
          >
            {detail.image ? (
              <img src={detail.image} alt={draft.visual || "画面"} className="size-full object-cover" />
            ) : (
              <span className="flex flex-col items-center gap-1 px-1">
                <ImageOff className="size-5" />
                还没有画面
              </span>
            )}
          </button>
          <Button
            size="sm"
            variant={detail.hasImage ? "default" : "primary"}
            disabled={jobsBlocked || !canDraw || !(draft.prompt ?? "").trim()}
            title={jobsBlocked ? "有未保存的修改或任务在运行" : undefined}
            onClick={onDraw}
          >
            {detail.hasImage ? <RefreshCw /> : <ImagePlus />}
            {detail.hasImage ? "重画" : "出图"}
          </Button>
        </div>
        <div className="flex min-w-0 flex-col gap-3.5">
          <div className="grid gap-3.5 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <Field label="海报标题" hint={`AI 会把它写进画面，最多 ${MAX_POSTER_TITLE} 个字；空着就不写字`}>
              <Input
                value={draft.posterTitle ?? ""}
                disabled={locked}
                maxLength={MAX_POSTER_TITLE}
                placeholder="例如：完璧归赵"
                onChange={(e) => onUpdate((s) => ({ ...s, posterTitle: e.target.value }))}
              />
            </Field>
            <Field label="标题字体" hint="和画风相配，例如书法、宋体、手写体">
              <Input
                value={draft.titleStyle ?? ""}
                disabled={locked}
                maxLength={40}
                placeholder="例如：苍劲的金色毛笔书法字"
                onChange={(e) => onUpdate((s) => ({ ...s, titleStyle: e.target.value }))}
              />
            </Field>
          </div>
          <Field label="画面说明" hint="只给自己看，不影响出图" hintInline>
            <Input
              value={draft.visual ?? ""}
              disabled={locked}
              maxLength={30}
              onChange={(e) => onUpdate((s) => ({ ...s, visual: e.target.value }))}
            />
          </Field>
          <Field label="画面描述" hint="画什么：主体、场景、时代细节、光线氛围。不写画风、比例和标题文字">
            <Textarea
              rows={4}
              value={draft.prompt ?? ""}
              disabled={locked}
              placeholder="例如：战国时期赵国的宫殿前，蔺相如手捧和氏璧站在台阶上，远处是巍峨的城墙，夕阳斜照……"
              onChange={(e) => onUpdate((s) => ({ ...s, prompt: e.target.value }))}
            />
          </Field>
          <Field label="画风" hint="怎么画：媒介、笔触、色调、光线。海报构图和标题的要求出图时会自动加上">
            <Textarea
              rows={3}
              value={draft.imageStyle ?? ""}
              disabled={locked}
              onChange={(e) => onUpdate((s) => ({ ...s, imageStyle: e.target.value }))}
            />
          </Field>
          {changed ? (
            <Hint className="font-semibold text-warn-ink">改了标题、画面描述或画风，保存后点「重画」才会用上。</Hint>
          ) : detail.hasImage && (draft.posterTitle ?? "").trim() ? (
            <Hint>标题是 AI 画进图里的，偶尔会写错字，看一眼大图，不对就点「重画」。</Hint>
          ) : null}
        </div>
      </div>
    </Card>
  );
};
