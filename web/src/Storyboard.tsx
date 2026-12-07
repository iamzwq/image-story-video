import {
  BookOpen,
  ChevronDown,
  ChevronUp,
  Clock,
  ImageOff,
  ImagePlus,
  RefreshCw,
  Sparkles,
  User,
} from "lucide-react";
import React, { useRef, useState } from "react";
import type { EpisodeDetail, Scene, SceneImage, Storyboard } from "./api";
import { formatElapsed } from "./api";
import { Button, Card, Chip, Disclosure, Field, Hint, Input, Segmented, Textarea } from "./components/ui";
import { VoicePicker } from "./ui";

type Update = (fn: (sb: Storyboard) => Storyboard) => void;

const sectionLabel = "text-label font-extrabold";

export const StoryboardSettings: React.FC<{
  sb: Storyboard;
  locked: boolean;
  defaultOpen: boolean;
  onUpdate: Update;
  onRestyle: () => void;
}> = ({ sb, locked, defaultOpen, onUpdate, onRestyle }) => {
  const [open, setOpen] = useState(defaultOpen);
  const fps = sb.fps ?? 30;
  const fpsOptions = [
    { value: "24", label: "24 fps（长视频推荐，导出快 20%）" },
    { value: "30", label: "30 fps" },
  ];
  if (fps !== 24 && fps !== 30) {
    fpsOptions.push({ value: String(fps), label: `${fps} fps（自定义）` });
  }
  return (
    <Card>
      <Disclosure title="整体设置" meta="标题、画风、配音、帧率" open={open} onOpenChange={setOpen}>
        <div className="flex flex-col gap-4">
          <div className="grid gap-4 md:grid-cols-2">
            <Field label="标题">
              <Input
                value={sb.title ?? ""}
                disabled={locked}
                onChange={(e) => onUpdate((s) => ({ ...s, title: e.target.value }))}
              />
            </Field>
            <Field label="副标题">
              <Input
                value={sb.subtitle ?? ""}
                disabled={locked}
                onChange={(e) => onUpdate((s) => ({ ...s, subtitle: e.target.value }))}
              />
            </Field>
          </div>
          <Field
            label="画风"
            hint="会拼在每条出图提示词的末尾，让所有图片拼起来像同一幅长卷。末尾那段长卷的构图要求不要删；改了画风，已有的图片要重画才会用上新画风。"
          >
            <Textarea
              rows={4}
              value={sb.imageStyle ?? ""}
              disabled={locked}
              placeholder="例如：矿物颜料平涂，墨线勾形……（写怎么画，不写画什么；不要写纸张、绢本、边框）"
              onChange={(e) => onUpdate((s) => ({ ...s, imageStyle: e.target.value }))}
            />
          </Field>
          <div>
            <Button size="sm" disabled={locked} onClick={onRestyle}>
              <Sparkles />
              让 AI 按内容推荐画风
            </Button>
          </div>
          <div className="flex flex-col gap-1.5">
            <VoicePicker
              voice={sb.voice ?? "zh-CN-YunxiNeural"}
              rate={sb.rate ?? "+0%"}
              disabled={locked}
              onChange={(voice, rate) => onUpdate((s) => ({ ...s, voice, rate }))}
            />
            <Hint>改了音色或语速，保存后会重新配音（免费，句子多时要一两分钟）。</Hint>
          </div>
          <div className="flex flex-col gap-1.5">
            <span className={sectionLabel}>视频帧率</span>
            <div className="flex flex-wrap items-center gap-2.5">
              <Segmented
                label="视频帧率"
                value={String(fps)}
                disabled={locked}
                options={fpsOptions}
                onChange={(v) => onUpdate((s) => ({ ...s, fps: Number(v) }))}
              />
            </div>
            <Hint>缓慢移动的插画 24 fps 与 30 fps 肉眼几乎无差别，10–20 分钟长视频可显著缩短导出时间。</Hint>
          </div>
          <p className="text-muted">
            画面：横屏 16:9，各张图从左到右拼成一幅长卷。改图片张数要重写分镜，图片也要全部重画。
          </p>
        </div>
      </Disclosure>
    </Card>
  );
};

type Filter = "all" | "missing";

// 画面多时默认只显示前几段，点「展开全部」再显示其余的
const PREVIEW_SCENES = 3;

/** 前 limit 个画面段（连同夹在中间的章节行）在列表里结束的位置 */
const cutAfter = (scenes: Scene[], limit: number) => {
  let count = 0;
  for (let i = 0; i < scenes.length; i++) {
    if (scenes[i].type !== "chapter" && ++count > limit) {
      return i;
    }
  }
  return scenes.length;
};

export const SceneList: React.FC<{
  detail: EpisodeDetail;
  sb: Storyboard;
  locked: boolean;
  jobsBlocked: boolean;
  onRedraw: (id: string) => void;
  onZoom: (url: string, alt?: string) => void;
}> = ({ detail, sb, locked, jobsBlocked, onRedraw, onZoom }) => {
  const [filter, setFilter] = useState<Filter>("all");
  const [expanded, setExpanded] = useState(false);
  const sectionRef = useRef<HTMLElement>(null);
  const isOwn = (sc: Scene) => sc.type !== "chapter" && !sc.imageFrom;
  const isMissing = (sc: Scene) => isOwn(sc) && !detail.sceneImages[sc.id];
  const byId = new Map(sb.scenes.map((sc) => [sc.id, sc]));
  const missing = sb.scenes.filter(isMissing).length;
  const activeFilter: Filter = missing === 0 ? "all" : filter;
  const shown = sb.scenes.filter((sc) => (activeFilter === "missing" ? isMissing(sc) : true));
  const imageCount = sb.scenes.filter(isOwn).length;
  const segmentCount = sb.scenes.filter((sc) => sc.type !== "chapter").length;
  const shownCount = shown.filter((sc) => sc.type !== "chapter").length;
  const foldable = shownCount > PREVIEW_SCENES;
  const visible = foldable && !expanded ? shown.slice(0, cutAfter(shown, PREVIEW_SCENES)) : shown;

  const collapse = () => {
    setExpanded(false);
    sectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  return (
    <section ref={sectionRef} className="flex scroll-mt-4 flex-col gap-3">
      <div className="mt-1 flex flex-wrap items-center justify-between gap-2.5">
        <h2 className="text-xl">
          画面（{imageCount} 张图{segmentCount > imageCount ? ` · ${segmentCount} 段` : ""}）
        </h2>
        {missing > 0 ? (
          <Segmented
            label="筛选画面"
            size="sm"
            value={activeFilter}
            onChange={setFilter}
            options={[
              { value: "all", label: "全部" },
              { value: "missing", label: `缺图 ${missing}` },
            ]}
          />
        ) : null}
      </div>
      {locked ? <p className="text-muted">任务运行中，结束后才能操作。</p> : null}
      {shown.length === 0 ? <p className="text-muted">没有符合条件的画面。</p> : null}
      {visible.map((sc) =>
        sc.type === "chapter" ? (
          <div
            key={sc.id}
            className="flex flex-wrap items-baseline gap-2.5 rounded-base border-2 border-ink bg-ink px-3.5 py-2.5 text-white"
          >
            <Chip>
              <BookOpen />
              章节
            </Chip>
            <strong className="font-black">{[sc.kicker, sc.title].filter(Boolean).join(" · ")}</strong>
            {sc.lines.length ? <span className="text-white/65">{sc.lines.join("")}</span> : null}
          </div>
        ) : (
          <SceneCard
            key={sc.id}
            scene={sc}
            sourceVisual={sc.imageFrom ? byId.get(sc.imageFrom)?.visual : undefined}
            image={detail.sceneImages[sc.imageFrom ?? sc.id]}
            duration={detail.durations[sc.id]}
            jobsBlocked={jobsBlocked}
            onRedraw={() => onRedraw(sc.id)}
            onZoom={onZoom}
          />
        ),
      )}
      {foldable ? (
        expanded ? (
          <Button block onClick={collapse}>
            <ChevronUp strokeWidth={3} />
            收起，只看前 {PREVIEW_SCENES} 段
          </Button>
        ) : (
          <Button block onClick={() => setExpanded(true)}>
            <ChevronDown strokeWidth={3} />
            展开全部（还有 {shownCount - PREVIEW_SCENES} 段）
          </Button>
        )
      ) : null}
    </section>
  );
};

const SceneCard: React.FC<{
  scene: Scene;
  sourceVisual?: string;
  image?: SceneImage;
  duration?: number;
  jobsBlocked: boolean;
  onRedraw: () => void;
  onZoom: (url: string, alt?: string) => void;
}> = ({ scene, sourceVisual, image, duration, jobsBlocked, onRedraw, onZoom }) => {
  const [showAllLines, setShowAllLines] = useState(false);
  const fullText = scene.lines.join("");
  const longText = fullText.length > 140;
  const visual = scene.visual || sourceVisual || "（没有画面说明）";

  return (
    <article className="grid grid-cols-[132px_minmax(0,1fr)] gap-4 rounded-base border-2 border-ink bg-white p-3 shadow-brutal-sm md:grid-cols-[200px_minmax(0,1fr)]">
      <button
        type="button"
        className="aspect-video cursor-zoom-in self-start overflow-hidden rounded-sm border-2 border-ink bg-[repeating-linear-gradient(135deg,var(--color-paper)_0_10px,var(--color-paper-deep)_10px_20px)] text-xs font-semibold text-muted disabled:cursor-default"
        disabled={!image}
        onClick={() => image && onZoom(image.url, visual)}
      >
        {image ? (
          <img src={image.url} alt={visual} loading="lazy" className="size-full object-cover" />
        ) : (
          <span className="flex flex-col items-center gap-1 px-1">
            <ImageOff className="size-5" />
            待出图
          </span>
        )}
      </button>
      <div className="flex min-w-0 flex-col gap-2">
        <div className="flex items-start gap-2">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1 pt-1">
            <span className="rounded-sm bg-ink px-1.5 font-mono text-xs leading-5 font-bold text-main">{scene.id}</span>
            <strong className="font-black">{visual}</strong>
            {duration !== undefined ? (
              <span className="inline-flex items-center gap-0.5 text-xs text-muted">
                <Clock className="size-3" />
                {formatElapsed(duration)}
              </span>
            ) : null}
          </div>
          {!scene.imageFrom ? (
            <Button
              size="sm"
              variant={image ? "default" : "primary"}
              disabled={jobsBlocked || !(scene.prompt ?? "").trim()}
              title={jobsBlocked ? "有未保存的修改或任务在运行" : undefined}
              onClick={onRedraw}
            >
              {image ? <RefreshCw /> : <ImagePlus />}
              {image ? "重画" : "出图"}
            </Button>
          ) : null}
        </div>
        {fullText ? (
          <div>
            <p className={longText && !showAllLines ? "line-clamp-3 text-reading" : "text-reading"}>{fullText}</p>
            {longText ? (
              <Button variant="link" size="sm" className="mt-0.5 px-0" onClick={() => setShowAllLines((v) => !v)}>
                {showAllLines ? "收起台词" : `展开全部台词（${fullText.length} 字）`}
              </Button>
            ) : null}
          </div>
        ) : (
          <p className="text-reading text-muted">（没有台词，停留 {scene.hold ?? 2} 秒）</p>
        )}
        {scene.imageFrom || (scene.cast && scene.cast.length > 0) ? (
          <div className="flex flex-wrap gap-1.5">
            {scene.imageFrom ? <Chip>共用 {scene.imageFrom} 画面</Chip> : null}
            {(scene.cast ?? []).map((n) => (
              <Chip key={n}>
                <User />
                {n}
              </Chip>
            ))}
          </div>
        ) : null}
      </div>
    </article>
  );
};
