import {
  BookOpen,
  BookUser,
  Check,
  ChevronDown,
  ChevronUp,
  Clock,
  ImageOff,
  ImagePlus,
  Link2,
  Pencil,
  Plus,
  RefreshCw,
  Sparkles,
  Trash,
  TriangleExclamationPoint,
  User,
  UserPlus,
  Video,
} from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import type { EpisodeDetail, EpisodeSeries, Motion, Scene, SceneImage, Storyboard } from "./api";
import { sameText } from "./api";
import { Alert, Button, Card, Chip, Disclosure, Field, Hint, Input, Segmented, Select, Textarea } from "./components/ui";
import { MOTIONS } from "./constants";
import { cn } from "./lib/cn";
import { SeriesPicker, VoicePicker } from "./ui";

type Update = (fn: (sb: Storyboard) => Storyboard) => void;

const NO_ENTRIES: Record<string, string> = {};

/** 系列相关的操作：把角色加入系列库（replace：会替换库里已有的），把这一集的画风定为系列画风 */
export type SeriesActions = {
  addToSeries: (names: string[], replace: boolean) => void;
  setSeriesStyle: () => void;
};

const withSeries = (sb: Storyboard, series: string): Storyboard => {
  const next = { ...sb };
  if (series) {
    next.series = series;
  } else {
    delete next.series;
  }
  return next;
};

export const StoryboardSettings: React.FC<{
  sb: Storyboard;
  castImages: Record<string, string>;
  /** 保存过的分镜所属系列的情况 */
  series: EpisodeSeries | null;
  locked: boolean;
  dirty: boolean;
  defaultOpen: boolean;
  onUpdate: Update;
  onRestyle: () => void;
  onZoom: (url: string, alt?: string) => void;
  seriesActions: SeriesActions;
}> = ({ sb, castImages, series, locked, dirty, defaultOpen, onUpdate, onRestyle, onZoom, seriesActions }) => {
  const [open, setOpen] = useState(defaultOpen);
  const cast = sb.cast ?? NO_ENTRIES;
  // 改了系列还没保存时，下面的对照还是按原来的系列算的，先不显示
  const current = series && series.name === (sb.series ?? "") ? series : null;
  return (
    <Card>
      <Disclosure title="整体设置" meta="系列、画风、人物、读音、配音" open={open} onOpenChange={setOpen}>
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
          <div className="flex flex-col gap-2.5">
            <SeriesPicker
              // 保存后（可能新建了系列）重新读取系列列表
              key={series ? `${series.name}:${series.exists}` : ""}
              value={sb.series ?? ""}
              disabled={locked}
              onChange={(v) => onUpdate((s) => withSeries(s, v))}
              hint={
                <>
                  同一个系列的视频共用画风和角色库，人物跨集长得一样。选了还没有的系列，保存时新建，画风用这一集的。
                  <a href={`#/series${sb.series ? `/${encodeURIComponent(sb.series)}` : ""}`}>管理系列角色库</a>
                </>
              }
            />
            {current ? (
              <SeriesStyleStatus
                series={current}
                style={sb.imageStyle ?? ""}
                locked={locked}
                dirty={dirty}
                onUseSeriesStyle={() => onUpdate((s) => ({ ...s, imageStyle: current.imageStyle }))}
                onSetSeriesStyle={seriesActions.setSeriesStyle}
              />
            ) : null}
          </div>
          <Field
            label="画风"
            hint="会拼在每条出图提示词的末尾，让所有图片看起来是同一套作品。改了画风，已有的图片要重画才会用上新画风。"
          >
            <Textarea
              rows={4}
              value={sb.imageStyle ?? ""}
              disabled={locked}
              placeholder="例如：以绢帛为底，矿物颜料平涂，墨线勾形……（写怎么画，不写画什么）"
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
          <CastEditor
            cast={cast}
            images={castImages}
            series={current?.exists ? current : null}
            locked={locked}
            dirty={dirty}
            onZoom={onZoom}
            onChange={(next) => onUpdate((s) => ({ ...s, cast: next }))}
            onAddToSeries={seriesActions.addToSeries}
          />
          <PronunciationEditor
            value={sb.pronunciation ?? NO_ENTRIES}
            locked={locked}
            onChange={(next) => onUpdate((s) => ({ ...s, pronunciation: next }))}
          />
          <p className="text-muted">
            画面比例：<strong className="text-ink">{sb.aspect ?? "9:16"}</strong>（换比例要重写分镜，图片也要全部重画）
          </p>
        </div>
      </Disclosure>
    </Card>
  );
};

/** 这一集的画风和系列的一不一样；不一样时可以改用系列的画风，或者把这一集的画风定为系列画风 */
const SeriesStyleStatus: React.FC<{
  series: EpisodeSeries;
  style: string;
  locked: boolean;
  dirty: boolean;
  onUseSeriesStyle: () => void;
  onSetSeriesStyle: () => void;
}> = ({ series, style, locked, dirty, onUseSeriesStyle, onSetSeriesStyle }) => {
  if (series.error) {
    return <Alert tone="error">系列「{series.name}」的文件有问题：{series.error}</Alert>;
  }
  if (!series.exists) {
    return <Hint>还没有系列「{series.name}」，保存后新建。</Hint>;
  }
  const setButton = (
    <Button
      size="sm"
      disabled={locked || dirty || !style.trim()}
      title={dirty ? "先保存修改" : undefined}
      onClick={onSetSeriesStyle}
    >
      <Check strokeWidth={3} />
      把这一集的画风定为系列画风
    </Button>
  );
  if (!series.imageStyle.trim()) {
    return (
      <Alert tone="warn">
        <p>系列「{series.name}」还没有画风。</p>
        <div className="mt-2">{setButton}</div>
      </Alert>
    );
  }
  if (sameText(series.imageStyle, style)) {
    return <Hint>画风和系列「{series.name}」一致：角色库里外貌设定一样的角色，出图时直接用库里的定妆图。</Hint>;
  }
  return (
    <Alert tone="warn">
      <p>
        这一集的画风和系列「{series.name}」的不一样：角色库里的定妆图不能直接用，出图时会参考它们按这一集的画风重画。
      </p>
      <div className="mt-2 flex flex-wrap gap-2.5">
        <Button size="sm" disabled={locked} onClick={onUseSeriesStyle}>
          <RefreshCw />
          改用系列的画风
        </Button>
        {setButton}
      </div>
    </Alert>
  );
};

const sectionLabel = "text-label font-extrabold";

const CastEditor: React.FC<{
  cast: Record<string, string>;
  images: Record<string, string>;
  /** 所属系列（已经建好的）；不属于系列时是 null */
  series: EpisodeSeries | null;
  locked: boolean;
  dirty: boolean;
  onChange: (cast: Record<string, string>) => void;
  onZoom: (url: string, alt?: string) => void;
  onAddToSeries: (names: string[], replace: boolean) => void;
}> = ({ cast, images, series, locked, dirty, onChange, onZoom, onAddToSeries }) => {
  const names = Object.keys(cast);
  // 加入系列库用的是保存过的分镜，所以有没保存的修改时先不让加
  const blocked = locked || dirty;
  const blockedTitle = dirty ? "先保存修改" : undefined;
  const needsSaving = (name: string) => {
    const info = series?.cast[name];
    return Boolean(info && (info.status !== "same" || (images[name] && !info.sheetSaved)));
  };
  const pending = names.filter(needsSaving);
  return (
    <div className="flex flex-col gap-1.5">
      <span className={sectionLabel}>角色表</span>
      {names.length ? (
        <>
          <Hint>
            出图时先给每个角色画一张定妆图，之后有这个角色的画面都参考它，让人物前后长得一样。外貌只写各个画面都不变的特征；改了外貌，下次出图会自动重画定妆图。
          </Hint>
          {series ? (
            <div className="flex flex-wrap items-center gap-2.5">
              <Hint className="min-w-60 flex-1">
                这一集属于系列「{series.name}」：外貌设定和角色库里一样的角色，出图时直接用库里的定妆图；人物画得满意后加入系列库，之后几集写分镜时会沿用。
              </Hint>
              {pending.length > 1 ? (
                <Button
                  size="sm"
                  disabled={blocked}
                  title={blockedTitle}
                  onClick={() => onAddToSeries(pending, pending.some((n) => series.cast[n].status !== "new"))}
                >
                  <UserPlus />
                  全部加入系列库（{pending.length} 个）
                </Button>
              ) : null}
            </div>
          ) : null}
          <div className="grid grid-cols-[repeat(auto-fill,minmax(320px,1fr))] gap-3">
            {names.map((name) => {
              const info = series?.cast[name];
              // 这一集还没有定妆图、出图时会直接用库里的：先显示库里的
              const fromLibrary = !images[name] && info?.reusable ? info.sheet : null;
              const sheet = images[name] ?? fromLibrary;
              return (
                <div key={name} className="flex gap-3 rounded-base border-2 border-ink bg-paper p-2.5">
                  {sheet ? (
                    <button
                      type="button"
                      className="relative aspect-3/4 w-18 flex-none cursor-zoom-in overflow-hidden rounded-sm border-2 border-ink bg-white"
                      title={fromLibrary ? "系列角色库里的定妆图，出图时直接用" : undefined}
                      onClick={() => onZoom(sheet, name)}
                    >
                      <img src={sheet} alt={name} loading="lazy" className="size-full object-cover" />
                      {fromLibrary ? (
                        <span className="absolute inset-x-0 bottom-0 bg-ink text-center text-caption leading-4 font-bold text-main">
                          系列库
                        </span>
                      ) : null}
                    </button>
                  ) : (
                    <div className="grid aspect-3/4 w-18 flex-none place-items-center rounded-sm border-2 border-dashed border-ink bg-white p-1 text-center text-caption text-muted">
                      还没有定妆图
                    </div>
                  )}
                  <div className="flex min-w-0 flex-1 flex-col gap-1.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <strong className="mr-auto font-black">{name}</strong>
                      {info && info.person !== name ? (
                        <Chip tone="plain">
                          <User />
                          {info.person}的造型
                        </Chip>
                      ) : null}
                      {info ? (
                        needsSaving(name) ? (
                          <Button
                            size="sm"
                            disabled={blocked}
                            title={blockedTitle}
                            onClick={() => onAddToSeries([name], info.status !== "new")}
                          >
                            {info.status === "new" ? <UserPlus /> : <RefreshCw />}
                            {info.status === "new" ? "加入系列库" : "更新到系列库"}
                          </Button>
                        ) : (
                          <Chip>
                            <BookUser />
                            已在系列库
                          </Chip>
                        )
                      ) : null}
                    </div>
                    {info?.status === "changed" ? (
                      <Hint className="text-warn-ink">外貌设定和系列库里的不一样，出图时会参考库里的定妆图重画。</Hint>
                    ) : null}
                    <Textarea
                      aria-label={`${name}的外貌`}
                      rows={3}
                      value={cast[name]}
                      disabled={locked}
                      onChange={(e) => onChange({ ...cast, [name]: e.target.value })}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </>
      ) : (
        <Hint>这一集没有需要固定长相的人物。</Hint>
      )}
    </div>
  );
};

const PronunciationEditor: React.FC<{
  value: Record<string, string>;
  locked: boolean;
  onChange: (value: Record<string, string>) => void;
}> = ({ value, locked, onChange }) => {
  // 一边输入一边改对象的键会打乱顺序，所以编辑时用列表，只把填完整的行写回分镜
  const [rows, setRows] = useState<[string, string][]>(() => Object.entries(value));
  const emitted = useRef(value);
  useEffect(() => {
    if (value !== emitted.current) {
      emitted.current = value;
      setRows(Object.entries(value));
    }
  }, [value]);

  const commit = (next: [string, string][]) => {
    setRows(next);
    const obj = Object.fromEntries(
      next.filter(([w, s]) => w.trim() && s.trim()).map(([w, s]) => [w.trim(), s.trim()]),
    );
    emitted.current = obj;
    onChange(obj);
  };

  return (
    <div className="flex flex-col gap-1.5">
      <span className={sectionLabel}>读音纠正</span>
      <Hint>
        只影响配音，字幕仍显示原文。例如「单于」念「蝉于」、「221年」念「二百二十一年」。没填完整的行不会保存。
      </Hint>
      <div className="flex flex-col gap-2">
        {rows.map(([word, say], i) => {
          const incomplete = !(word.trim() && say.trim());
          return (
            <div
              key={i}
              className="grid max-w-140 grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)_auto] items-center gap-2"
            >
              <Input
                aria-label="原文"
                className={cn(incomplete && "border-dashed")}
                value={word}
                placeholder="原文"
                disabled={locked}
                onChange={(e) => commit(rows.map((r, j) => (j === i ? [e.target.value, r[1]] : r)))}
              />
              <span className="font-semibold text-muted">念作</span>
              <Input
                aria-label="配音念的字"
                className={cn(incomplete && "border-dashed")}
                value={say}
                placeholder="配音念的字"
                disabled={locked}
                onChange={(e) => commit(rows.map((r, j) => (j === i ? [r[0], e.target.value] : r)))}
              />
              <Button
                size="sm"
                className="w-8 px-0"
                disabled={locked}
                aria-label="删除"
                onClick={() => commit(rows.filter((_, j) => j !== i))}
              >
                <Trash />
              </Button>
            </div>
          );
        })}
      </div>
      <div className="mt-1">
        <Button size="sm" disabled={locked} onClick={() => setRows([...rows, ["", ""]])}>
          <Plus strokeWidth={3} />
          添加一项
        </Button>
      </div>
    </div>
  );
};

type Filter = "all" | "missing" | "changed";

// 画面多时默认只显示前几个，点「展开全部」再显示其余的
const PREVIEW_SCENES = 3;

/** 前 limit 个画面（连同夹在中间的章节行）在列表里结束的位置 */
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
  onUpdate: Update;
  onRedraw: (id: string) => void;
  onZoom: (url: string, alt?: string) => void;
}> = ({ detail, sb, locked, jobsBlocked, onUpdate, onRedraw, onZoom }) => {
  const [filter, setFilter] = useState<Filter>("all");
  const [expanded, setExpanded] = useState(false);
  const sectionRef = useRef<HTMLElement>(null);
  const castNames = Object.keys(sb.cast ?? NO_ENTRIES);
  const aspect = (sb.aspect ?? "9:16").replace(":", " / ");
  const isMissing = (sc: Scene) => sc.type !== "chapter" && !sc.reuse && !detail.sceneImages[sc.id];
  const isChanged = (sc: Scene) => {
    const img = detail.sceneImages[sc.id];
    return Boolean(img && img.prompt !== null && img.prompt !== (sc.prompt ?? ""));
  };
  const missing = sb.scenes.filter(isMissing).length;
  const changed = sb.scenes.filter(isChanged).length;
  const shown = sb.scenes.filter((sc) =>
    filter === "missing" ? isMissing(sc) : filter === "changed" ? isChanged(sc) : true,
  );
  const imageCount = sb.scenes.filter((sc) => sc.type !== "chapter").length;
  const shownCount = shown.filter((sc) => sc.type !== "chapter").length;
  const foldable = shownCount > PREVIEW_SCENES;
  const visible = foldable && !expanded ? shown.slice(0, cutAfter(shown, PREVIEW_SCENES)) : shown;

  const collapse = () => {
    setExpanded(false);
    sectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const updateScene = (id: string, patch: Partial<Scene>) =>
    onUpdate((s) => ({ ...s, scenes: s.scenes.map((x) => (x.id === id ? { ...x, ...patch } : x)) }));

  return (
    <section ref={sectionRef} className="flex scroll-mt-4 flex-col gap-3">
      <div className="mt-1 flex flex-wrap items-center justify-between gap-2.5">
        <h2 className="text-xl">画面（{imageCount} 个）</h2>
        <Segmented
          label="筛选画面"
          size="sm"
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: "全部" },
            { value: "missing", label: `缺图 ${missing}` },
            { value: "changed", label: `提示词改过 ${changed}` },
          ]}
        />
      </div>
      {locked ? <p className="text-muted">任务运行中，结束后才能修改分镜。</p> : null}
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
            image={detail.sceneImages[sc.id]}
            reuseImage={sc.reuse ? detail.sceneImages[sc.reuse] : undefined}
            duration={detail.durations[sc.id]}
            changed={isChanged(sc)}
            castNames={castNames}
            aspect={aspect}
            locked={locked}
            jobsBlocked={jobsBlocked}
            onChange={(patch) => updateScene(sc.id, patch)}
            onRedraw={() => onRedraw(sc.id)}
            onZoom={onZoom}
          />
        ),
      )}
      {foldable ? (
        expanded ? (
          <Button block onClick={collapse}>
            <ChevronUp strokeWidth={3} />
            收起，只看前 {PREVIEW_SCENES} 个
          </Button>
        ) : (
          <Button block onClick={() => setExpanded(true)}>
            <ChevronDown strokeWidth={3} />
            展开全部（还有 {shownCount - PREVIEW_SCENES} 个画面）
          </Button>
        )
      ) : null}
    </section>
  );
};

const SceneCard: React.FC<{
  scene: Scene;
  image?: SceneImage;
  reuseImage?: SceneImage;
  duration?: number;
  changed: boolean;
  castNames: string[];
  aspect: string;
  locked: boolean;
  jobsBlocked: boolean;
  onChange: (patch: Partial<Scene>) => void;
  onRedraw: () => void;
  onZoom: (url: string, alt?: string) => void;
}> = ({ scene, image, reuseImage, duration, changed, castNames, aspect, locked, jobsBlocked, onChange, onRedraw, onZoom }) => {
  const [editing, setEditing] = useState(false);
  const shown = image ?? reuseImage;
  const motion = MOTIONS.find((m) => m.id === scene.motion)?.label;
  return (
    <article
      className={cn(
        "grid grid-cols-[96px_minmax(0,1fr)] gap-4 rounded-base border-2 border-ink bg-white p-3 transition-shadow md:grid-cols-[132px_minmax(0,1fr)]",
        editing ? "shadow-brutal" : "shadow-brutal-sm",
      )}
    >
      <button
        type="button"
        className="max-h-59 cursor-zoom-in self-start overflow-hidden rounded-sm border-2 border-ink bg-[repeating-linear-gradient(135deg,var(--color-paper)_0_10px,var(--color-paper-deep)_10px_20px)] text-xs font-semibold text-muted disabled:cursor-default"
        style={{ aspectRatio: aspect }}
        disabled={!shown}
        onClick={() => shown && onZoom(shown.url, scene.visual || scene.id)}
      >
        {shown ? (
          <img src={shown.url} alt={scene.visual || scene.id} loading="lazy" className="size-full object-cover" />
        ) : (
          <span className="flex flex-col items-center gap-1 px-1">
            {scene.reuse ? <Link2 className="size-5" /> : <ImageOff className="size-5" />}
            {scene.reuse ? `复用 ${scene.reuse}` : "待出图"}
          </span>
        )}
      </button>
      <div className="flex min-w-0 flex-col gap-2">
        <div className="flex items-start gap-2">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1 pt-1">
            <span className="rounded-sm bg-ink px-1.5 font-mono text-xs leading-5 font-bold text-main">{scene.id}</span>
            <strong className="font-black">{scene.visual || "（没有画面说明）"}</strong>
            {duration !== undefined ? (
              <span className="inline-flex items-center gap-0.5 text-xs text-muted">
                <Clock className="size-3" />
                {duration} 秒
              </span>
            ) : null}
          </div>
          <div className="flex flex-none gap-2">
            <Button size="sm" variant={editing ? "dark" : "default"} disabled={locked} onClick={() => setEditing(!editing)}>
              {editing ? <ChevronUp strokeWidth={3} /> : <Pencil />}
              {editing ? "收起" : "编辑"}
            </Button>
            {scene.reuse ? null : (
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
            )}
          </div>
        </div>
        {editing ? (
          <SceneEditor scene={scene} castNames={castNames} locked={locked} onChange={onChange} />
        ) : (
          <>
            <p className="text-reading">
              {scene.lines.join("") || <span className="text-muted">（没有台词，停留 {scene.hold ?? 2} 秒）</span>}
            </p>
            {scene.reuse ? (
              <p className="text-muted">复用 {scene.reuse} 的图片，不用单独出图</p>
            ) : (
              <p className="text-label text-muted">
                {scene.prompt || <span className="font-semibold text-warn-ink">还没有出图提示词</span>}
              </p>
            )}
            <div className="flex flex-wrap gap-1.5">
              {(scene.cast ?? []).map((n) => (
                <Chip key={n}>
                  <User />
                  {n}
                </Chip>
              ))}
              {motion ? (
                <Chip tone="plain">
                  <Video />
                  镜头：{motion}
                </Chip>
              ) : null}
              {scene.follow ? (
                <Chip tone="plain">
                  <Link2 />
                  延续 {scene.follow} 的场景
                </Chip>
              ) : null}
              {changed ? (
                <Chip tone="warn">
                  <TriangleExclamationPoint />
                  提示词改过，重画后才会用上
                </Chip>
              ) : null}
            </div>
          </>
        )}
      </div>
    </article>
  );
};

const splitLines = (text: string) =>
  text
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);

const SceneEditor: React.FC<{
  scene: Scene;
  castNames: string[];
  locked: boolean;
  onChange: (patch: Partial<Scene>) => void;
}> = ({ scene, castNames, locked, onChange }) => {
  // 台词按行编辑：保留输入中的空行，写回分镜时去掉
  const joined = scene.lines.join("\n");
  const [linesText, setLinesText] = useState(joined);
  // 分镜被外面换掉了（放弃修改、任务结束后重新加载）时跟着更新；自己正在输入时不打断
  useEffect(() => {
    setLinesText((text) => (splitLines(text).join("\n") === joined ? text : joined));
  }, [joined]);
  const cast = scene.cast ?? [];
  return (
    <div className="flex flex-col gap-3 pt-1">
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="画面说明">
          <Input
            value={scene.visual ?? ""}
            maxLength={16}
            disabled={locked}
            onChange={(e) => onChange({ visual: e.target.value })}
          />
        </Field>
        <Field label="镜头运动" nativeLabel={false}>
          <Select
            value={scene.motion ?? ""}
            disabled={locked}
            items={[{ value: "", label: "自动" }, ...MOTIONS.map((m) => ({ value: m.id, label: m.label }))]}
            onChange={(v) => onChange({ motion: (v || undefined) as Motion | undefined })}
          />
        </Field>
      </div>
      <Field label="台词" hint="一行一句。改了台词，保存后会重新配音，字幕也跟着变。">
        <Textarea
          rows={Math.max(2, linesText.split("\n").length)}
          value={linesText}
          disabled={locked}
          onChange={(e) => {
            setLinesText(e.target.value);
            onChange({ lines: splitLines(e.target.value) });
          }}
        />
      </Field>
      {scene.reuse ? null : (
        <Field
          label="出图提示词"
          hint="只写画面内容：主体、动作、场景、景别、光线。画风和画面比例会自动加上；画面里不要出现文字。"
        >
          <Textarea
            rows={4}
            value={scene.prompt ?? ""}
            disabled={locked}
            onChange={(e) => onChange({ prompt: e.target.value })}
          />
        </Field>
      )}
      {castNames.length && !scene.reuse ? (
        <div className="flex flex-col gap-1.5">
          <span className={sectionLabel}>画面里的角色</span>
          <div className="flex flex-wrap gap-1.5">
            {castNames.map((n) => {
              const on = cast.includes(n);
              return (
                <button
                  key={n}
                  type="button"
                  aria-pressed={on}
                  className={cn(
                    "inline-flex cursor-pointer items-center gap-1 rounded-full border-2 border-ink px-2.5 text-xs leading-5 font-semibold disabled:cursor-not-allowed disabled:opacity-55",
                    on ? "bg-main shadow-brutal-sm" : "bg-white hover:bg-main-soft",
                  )}
                  disabled={locked}
                  onClick={() => {
                    const next = on ? cast.filter((x) => x !== n) : [...cast, n];
                    onChange({ cast: next.length ? next : undefined });
                  }}
                >
                  {on ? <Check className="size-3" strokeWidth={3.5} /> : <Plus className="size-3" strokeWidth={3} />}
                  {n}
                </button>
              );
            })}
          </div>
          <Hint>选中的角色出图时会参考他的定妆图；提示词里直接写角色名，不用再写长相。</Hint>
        </div>
      ) : null}
    </div>
  );
};
