import {
  ArrowRight,
  AudioLines,
  Captions,
  Check,
  Clapperboard,
  Copy,
  Download,
  FileText,
  FolderOpen,
  ImageDown,
  ImageOff,
  ImagePlus,
  ListOrdered,
  Music,
  Palette,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
  Undo2,
  Zap,
} from "lucide-react";
import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import type { Chapter } from "../../src/types";
import type { EpisodeDetail, EpisodeSettings, Ready } from "./api";
import { errorCode, errorText, formatDuration, formatSize, formatTime, isActive, request } from "./api";
import {
  Alert,
  Badge,
  Button,
  buttonClass,
  Card,
  CardTitle,
  Dialog,
  Disclosure,
  Field,
  Hint,
  Input,
  Lightbox,
  Page,
  PageHeader,
  Segmented,
  Spinner,
  Textarea,
} from "./components/ui";
import type { Tone } from "./components/ui";
import { DEFAULT_OPTIONS, PACES } from "./constants";
import { takeFlash, useLeaveGuard, usePageRefresh } from "./hooks";
import { JobPanel } from "./JobPanel";
import { cn } from "./lib/cn";
import { AmbienceFields, SettingsLink, VoicePicker } from "./ui";

const Preview = React.lazy(() => import("./Preview").then((m) => ({ default: m.Preview })));

type Notice = { tone: "ok" | "warn" | "error"; text: string; code?: string };
type DialogState =
  | { kind: "confirm"; title: string; body: React.ReactNode; action: string; run: () => void }
  | { kind: "zoom"; url: string; alt?: string };

const STEPS = ["文案", "AI 准备", "出图", "导出"];
const STEP_INDEX = { script: 1, image: 2, ready: 3, done: 4 };
// 导出速度：画面静止，ffmpeg 编码约 15 倍速，再加上渲染背景和封面的半分钟
const exportMinutes = (seconds: number) => Math.max(1, Math.round(seconds / 15 / 60 + 0.5));

const scriptTitles = (name: string) => {
  const [title, subtitle = ""] = name
    .replace(/\.md$/i, "")
    .replace(/^\d+[.\s_-]*/, "")
    .split("——");
  return { title: title.trim(), subtitle: subtitle.trim() };
};

const downloadUrl = (url: string, name: string) => `${url}&download=${encodeURIComponent(name)}`;

const sameJson = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

/** 「下一步」卡片：角标 + 标题 + 说明 + 操作。tone 为 ok 时角标带对勾 */
const StepCard: React.FC<{ tag: string; tone?: Tone; title: string; children: React.ReactNode }> = ({
  tag,
  tone = "accent",
  title,
  children,
}) => (
  <Card className="flex flex-col gap-3">
    <div className="flex flex-wrap items-center gap-2.5">
      <Badge tone={tone} className="px-2.5 py-0.5 text-label [&_svg]:size-3.5">
        {tone === "ok" ? <Check strokeWidth={3} /> : <ArrowRight strokeWidth={3} />}
        {tag}
      </Badge>
      <h2 className="text-xl">{title}</h2>
    </div>
    {children}
  </Card>
);

const Actions: React.FC<{ className?: string; children: React.ReactNode }> = ({ className, children }) => (
  <div className={cn("flex flex-wrap items-center gap-3", className)}>{children}</div>
);

export const EpisodePage: React.FC<{ id: string; ready: Ready | null; onChanged: () => void }> = ({
  id,
  ready,
  onChanged,
}) => {
  const [detail, setDetail] = useState<EpisodeDetail | null>(null);
  const [loadError, setLoadError] = useState("");
  const [draft, setDraft] = useState<EpisodeSettings | null>(null);
  const [dirty, setDirty] = useState(false);
  const dirtyRef = useRef(false);
  const [scriptDirty, setScriptDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(() => {
    const flash = takeFlash();
    return flash ? { tone: "warn", text: flash } : null;
  });
  const [dialog, setDialog] = useState<DialogState | null>(null);

  const markDirty = (value: boolean) => {
    dirtyRef.current = value;
    setDirty(value);
  };

  const load = useCallback(async () => {
    try {
      const d = await request<EpisodeDetail>(`/api/episodes/${id}`);
      setDetail(d);
      setLoadError("");
      if (!dirtyRef.current) {
        setDraft(d.episode ? structuredClone(d.episode) : null);
      }
    } catch (e) {
      setLoadError(errorText(e));
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);
  const busy = isActive(detail?.job);
  // 任务运行时定时刷新，切回这一页时也刷新
  usePageRefresh(load, busy ? 4000 : null);
  useLeaveGuard(dirty || scriptDirty);

  if (!detail) {
    return (
      <Page>
        {loadError ? (
          <Alert tone="error">
            {loadError} <a href="#/">回首页</a>
          </Alert>
        ) : (
          <p className="text-muted">加载中…</p>
        )}
      </Page>
    );
  }

  const saved = detail.episode;
  const locked = busy;
  const jobsBlocked = busy || dirty || scriptDirty;
  const step = STEP_INDEX[detail.stage];
  const price = ready?.imagePrice ? `约 ${ready.imagePrice.toFixed(2)} 元` : "";

  const startJob = async (kind: string) => {
    setNotice(null);
    setDialog(null);
    try {
      await request(`/api/episodes/${id}/jobs`, "POST", { kind });
      await load();
      onChanged();
    } catch (e) {
      setNotice({ tone: "error", text: errorText(e), code: errorCode(e) });
    }
  };

  const confirm = (title: string, body: React.ReactNode, action: string, kind: string) =>
    setDialog({ kind: "confirm", title, body, action, run: () => startJob(kind) });

  const reprepare = () =>
    confirm(
      "AI 重新准备",
      "大模型会按现在的文案重新纠正读音、重新设计画面（画风和画面描述），网页上改过的这几项会被覆盖，旧设置备份为 episode.bak.json。配音的其他设置不变。已有的画面要重画才会用上新的画面描述。",
      "重新准备",
      "prepare",
    );
  const redesign = () =>
    confirm(
      "AI 重新设计画面",
      "大模型会按文案重新设计画风和画面描述，读音和配音设置不变。已有的画面要重画才会用上。",
      "重新设计",
      "design",
    );
  const drawImage = () =>
    detail.hasImage
      ? confirm(
          "重画画面",
          `按现在的画面描述和画风重新出一张图，会重新收费${price ? `（${price}）` : ""}，原来的图会被替换。`,
          "重画",
          "image",
        )
      : startJob("image");
  const make = () =>
    confirm(
      "一键生成视频",
      `依次完成：${detail.prepared || detail.hasImage ? "" : "AI 准备 → "}配音 → ${detail.hasImage ? "" : "出图 → "}导出视频、纯音频和封面，中途不需要操作，已经做好的步骤会跳过。`,
      "开始",
      "make",
    );

  const update = (fn: (s: EpisodeSettings) => EpisodeSettings) => {
    setDraft((s) => (s ? fn(s) : s));
    markDirty(true);
  };

  const save = async () => {
    if (!draft) {
      return;
    }
    const pictureChanged = detail.hasImage && pictureFieldsChanged(draft, saved);
    setSaving(true);
    setNotice(null);
    try {
      await request(`/api/episodes/${id}/episode`, "PUT", { episode: draft });
      markDirty(false);
      await load();
      onChanged();
      setNotice({
        tone: "ok",
        text:
          "已保存，正在更新配音和时间线（声音没改的话几秒就好）。" +
          (pictureChanged ? "画面描述、标题或画风改了，点「重画」才会用上。" : ""),
      });
    } catch (e) {
      setNotice({ tone: "error", text: errorText(e) });
    } finally {
      setSaving(false);
    }
  };

  const discard = () => {
    markDirty(false);
    setDraft(saved ? structuredClone(saved) : null);
  };

  const unsavedHint =
    dirty || scriptDirty ? <p className="font-semibold text-warn-ink">有未保存的修改，先保存再继续。</p> : null;

  // 导出过、但之后又改了内容：「下一步」卡片底部留一行，还能找到上次的成片
  const pastExport =
    detail.video && detail.stage !== "done" ? (
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-t-2 border-dashed border-ink/25 pt-3 text-label">
        <span className="font-semibold text-muted">上次导出的成片（{formatTime(detail.video.mtime)}）：</span>
        <RevealButton episode={id} link />
        <DownloadLinks detail={detail} />
      </div>
    ) : null;

  const nextStep = () => {
    switch (detail.stage) {
      case "script":
        return (
          <StepCard tag="下一步" title="AI 准备">
            <p>
              AI 会纠正容易读错的字和数字，按文案内容设计一张竖版画面（画风和画面描述），再配好音。通常 1 分钟左右，花费几分钱。
            </p>
            <Actions>
              <Button variant="primary" disabled={jobsBlocked || !detail.hasScript} onClick={() => startJob("prepare")}>
                <Sparkles />
                AI 准备
              </Button>
              <Button disabled={jobsBlocked || !detail.hasScript} onClick={make}>
                <Zap />
                一键生成视频
              </Button>
              {!detail.timeline ? (
                <Button variant="link" disabled={jobsBlocked || !detail.hasScript} onClick={() => startJob("voice")}>
                  不用 AI，先配音（画面描述自己写）
                </Button>
              ) : null}
            </Actions>
            {unsavedHint}
            {ready && !ready.llm ? (
              <Alert tone="warn">
                还没有填写大模型设置，AI 准备之前先 <SettingsLink />
              </Alert>
            ) : null}
            {pastExport}
          </StepCard>
        );
      case "image":
        return (
          <StepCard tag="下一步" title="出图">
            <p>
              画面描述已经写好，可以在下面的「画面」里修改。出 1 张 1152×2048 的竖图{price ? `，${price}` : ""}，通常 10–30
              秒。也可以自己画好竖图，存成 <code>public/episodes/{id}/image.jpg</code>。
            </p>
            {ready && !ready.image ? (
              <Alert tone="warn">
                {ready.imageError} <SettingsLink />
              </Alert>
            ) : null}
            <Actions>
              <Button variant="primary" disabled={jobsBlocked || !ready?.image} onClick={() => startJob("image")}>
                <ImagePlus />
                出图
              </Button>
            </Actions>
            {unsavedHint}
            {pastExport}
          </StepCard>
        );
      case "ready":
        return (
          <StepCard tag="下一步" title="导出">
            <p>
              {detail.video?.stale
                ? "导出之后又改过配音、字幕或画面，重新导出才会更新成片。"
                : "画面和配音都好了。先在右边预览一遍，满意后导出视频、纯音频和封面。"}
              {detail.duration
                ? ` 视频时长 ${formatDuration(detail.duration)}，导出大约 ${exportMinutes(detail.duration)} 分钟。`
                : ""}
            </p>
            <Actions>
              <Button variant="primary" disabled={jobsBlocked} onClick={() => startJob("render")}>
                <Clapperboard />
                {detail.video ? "重新导出" : "导出"}
              </Button>
            </Actions>
            {unsavedHint}
            {pastExport}
          </StepCard>
        );
      case "done": {
        const { video, covers } = detail;
        return (
          <StepCard tag="已完成" tone="ok" title="视频、纯音频和封面都已导出">
            <div className="flex flex-wrap items-end gap-3">
              {covers.map((c) => (
                <button
                  key={c.name}
                  type="button"
                  className="w-24 flex-none cursor-zoom-in overflow-hidden rounded-base border-2 border-ink shadow-brutal-sm"
                  title="看大图"
                  onClick={() => setDialog({ kind: "zoom", url: c.url, alt: c.name })}
                >
                  <img src={c.url} alt={c.name} className="block w-full" />
                </button>
              ))}
            </div>
            <p>
              之后修改了文案、配音或画面，再导出一次就行。
              {video ? (
                <span className="mt-1 block text-label text-muted">
                  视频 {formatSize(video.size)} · 导出于 {formatTime(video.mtime)}
                </span>
              ) : null}
            </p>
            <Actions>
              {video ? <RevealButton episode={id} /> : null}
              <Button disabled={jobsBlocked} onClick={() => startJob("render")}>
                <RefreshCw />
                重新导出
              </Button>
            </Actions>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-label">
              <DownloadLinks detail={detail} />
            </div>
          </StepCard>
        );
      }
    }
  };

  return (
    <Page>
      <PageHeader
        eyebrow={
          <>
            第 {id} 集{detail.duration ? ` · ${formatDuration(detail.duration)}` : ""}
          </>
        }
        title={detail.title}
        subtitle={detail.subtitle || undefined}
        aside={
          <ol className="flex flex-wrap gap-1.5">
            {STEPS.map((name, i) => (
              <li
                key={name}
                className={cn(
                  "flex items-center gap-1.5 rounded-full border-2 border-ink py-1 pr-3 pl-1 text-label font-bold",
                  i < step ? "bg-ok" : i === step ? "bg-main shadow-brutal-sm" : "bg-white text-muted",
                )}
              >
                <span className="grid size-5 place-items-center rounded-full border-2 border-ink bg-white text-caption font-black text-ink">
                  {i < step ? <Check className="size-3" strokeWidth={4} /> : i + 1}
                </span>
                {name}
              </li>
            ))}
          </ol>
        }
      />

      {notice ? (
        <Alert tone={notice.tone} onClose={() => setNotice(null)}>
          {notice.text}
          {notice.code === "settings" ? (
            <>
              {" "}
              <SettingsLink />
            </>
          ) : null}
        </Alert>
      ) : null}
      {detail.episodeError ? (
        <Alert tone="error">设置文件有问题：{detail.episodeError}。可以修好这个文件，或者点「AI 准备」重新生成。</Alert>
      ) : null}

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_clamp(320px,30vw,440px)]">
        <div className="flex min-w-0 flex-col gap-5">
          {nextStep()}
          {saved ? (
            <div className="-mt-1 flex flex-wrap items-center gap-x-1 gap-y-0.5 text-label">
              <span className="mr-1 font-semibold text-muted">更多操作：</span>
              <Button variant="link" disabled={jobsBlocked} onClick={reprepare}>
                <Sparkles />
                AI 重新准备
              </Button>
              <Button variant="link" disabled={jobsBlocked} onClick={redesign}>
                <Palette />
                AI 重新设计画面
              </Button>
              <Button variant="link" disabled={jobsBlocked} onClick={() => startJob("voice")}>
                <AudioLines />
                重新生成配音和时间线
              </Button>
              {detail.stage !== "done" ? (
                <Button variant="link" disabled={jobsBlocked} onClick={make}>
                  <Zap />
                  一键做完剩下的步骤
                </Button>
              ) : null}
            </div>
          ) : null}
          {draft && saved ? (
            <>
              <PictureCard
                detail={detail}
                draft={draft}
                locked={locked}
                jobsBlocked={jobsBlocked}
                canDraw={Boolean(ready?.image)}
                onUpdate={update}
                onDraw={drawImage}
                onZoom={(url) => setDialog({ kind: "zoom", url, alt: draft.visual || "画面" })}
              />
              <SoundCard draft={draft} locked={locked} onUpdate={update} />
            </>
          ) : null}
          <ScriptCard
            detail={detail}
            locked={locked}
            startOpen={!saved}
            onDirty={setScriptDirty}
            onSaved={(d) => {
              setDetail(d);
              onChanged();
              setNotice({
                tone: "ok",
                text: d.hasEpisode
                  ? "文案已保存，正在重新配音（只合成改过的句子）。画面不会变，想按新文案重新设计画面，点「AI 重新设计画面」。"
                  : "文案已保存。",
              });
            }}
          />
        </div>

        {/* 单栏时任务进度和预览放在最上面，不用滚到底才看得到；右侧留出投影的位置 */}
        <aside className="flex flex-col gap-5 max-lg:order-first lg:sticky lg:top-4 lg:max-h-[calc(100dvh-32px)] lg:overflow-y-auto lg:pr-2 lg:pb-2">
          {detail.job ? (
            <JobPanel
              key={detail.job.id}
              job={detail.job}
              onFinished={() => {
                load();
                onChanged();
              }}
            />
          ) : null}
          <Card className="flex flex-col gap-3 p-4">
            <CardTitle className="mb-0">
              <Play />
              预览
            </CardTitle>
            {detail.timeline && detail.timelineVersion ? (
              <Suspense fallback={<p className="text-muted">加载播放器…</p>}>
                <Preview episode={id} timeline={detail.timeline} version={detail.timelineVersion} />
              </Suspense>
            ) : (
              <p className="text-muted">配好音后可以在这里预览，还没出图时先用深色背景。</p>
            )}
            {dirty ? <Hint>预览的是保存前的版本，保存后会自动更新。</Hint> : null}
            {detail.timeline ? (
              <Hint>
                成片的字幕由 ffmpeg 烧进画面，描边细节和这里略有差别。
              </Hint>
            ) : null}
          </Card>
          {detail.timeline?.chapters.length ? (
            <ChaptersCard chapters={detail.timeline.chapters} />
          ) : null}
        </aside>
      </div>

      {dirty ? (
        <div className="fixed right-0 bottom-0 left-0 z-20 flex flex-wrap items-center gap-3 border-t-2 border-ink bg-main px-4 py-3 md:left-sidebar md:px-8">
          <span className="font-semibold">有未保存的修改。保存后会更新配音和时间线（改了声音才会重新配音）。</span>
          <span className="flex-1" />
          <Button disabled={saving} onClick={discard}>
            <Undo2 />
            放弃修改
          </Button>
          <Button variant="dark" disabled={saving || locked} onClick={save}>
            {saving ? <Spinner /> : <Save />}
            {saving ? "保存中…" : "保存修改"}
          </Button>
        </div>
      ) : null}

      {dialog?.kind === "confirm" ? (
        <Dialog
          title={dialog.title}
          onClose={() => setDialog(null)}
          actions={
            <>
              <Button onClick={() => setDialog(null)}>取消</Button>
              <Button variant="primary" onClick={dialog.run}>
                {dialog.action}
              </Button>
            </>
          }
        >
          <p>{dialog.body}</p>
        </Dialog>
      ) : null}
      {dialog?.kind === "zoom" ? <Lightbox url={dialog.url} alt={dialog.alt} onClose={() => setDialog(null)} /> : null}
    </Page>
  );
};

type Update = (fn: (s: EpisodeSettings) => EpisodeSettings) => void;

/** 改了这些就要重画才会用上 */
const pictureFieldsChanged = (a: EpisodeSettings, b: EpisodeSettings | null) =>
  (["prompt", "imageStyle", "posterTitle", "titleStyle"] as const).some((k) => (a[k] ?? "") !== (b?.[k] ?? ""));

/** 画面（封面海报）：图片 + 标题、画面说明、画面描述、画风 */
const PictureCard: React.FC<{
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
            <Field label="海报标题" hint="AI 会把它写进画面，最多 8 个字；空着就不写字">
              <Input
                value={draft.posterTitle ?? ""}
                disabled={locked}
                maxLength={8}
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

/** 配音：音色语速、停顿、氛围声、读音纠正 */
const SoundCard: React.FC<{ draft: EpisodeSettings; locked: boolean; onUpdate: Update }> = ({
  draft,
  locked,
  onUpdate,
}) => {
  const pauses = draft.pauses ?? {};
  const pace =
    PACES.find((p) => (["line", "paragraph", "chapter"] as const).every((k) => (pauses[k] ?? -1) === p.pauses[k]))
      ?.value ?? "custom";
  const paceOptions = PACES.map((p) => ({ value: p.value, label: p.label }));
  if (pace === "custom") {
    paceOptions.push({ value: "custom", label: "自定义" });
  }
  return (
    <Card>
      <Disclosure title="配音" meta="音色、语速、停顿、氛围声、读音">
        <div className="flex flex-col gap-4">
          <VoicePicker
            voice={draft.voice ?? DEFAULT_OPTIONS.voice}
            rate={draft.rate ?? DEFAULT_OPTIONS.rate}
            disabled={locked}
            onChange={(voice, rate) => onUpdate((s) => ({ ...s, voice, rate }))}
          />
          <div className="flex flex-col gap-1.5">
            <span className="text-label font-extrabold">停顿</span>
            <Segmented
              label="停顿"
              value={pace}
              disabled={locked}
              options={paceOptions}
              onChange={(v) => {
                const preset = PACES.find((p) => p.value === v);
                if (preset) {
                  onUpdate((s) => ({ ...s, pauses: { ...s.pauses, ...preset.pauses } }));
                }
              }}
            />
            <Hint>句子、段落、章节之间停多久。</Hint>
          </div>
          <AmbienceFields
            ambience={draft.ambience ?? null}
            disabled={locked}
            onChange={(ambience) => onUpdate((s) => ({ ...s, ambience }))}
          />
          <PronunciationEditor
            value={draft.pronunciation ?? {}}
            locked={locked}
            onChange={(pronunciation) => onUpdate((s) => ({ ...s, pronunciation }))}
          />
          <Hint>改了音色、语速或读音，保存后会重新配音（免费，句子多时要一两分钟）；只改停顿和氛围声几秒就好。</Hint>
        </div>
      </Disclosure>
    </Card>
  );
};

/** 读音纠正：原文 → 配音时念的字，字幕仍显示原文 */
const PronunciationEditor: React.FC<{
  value: Record<string, string>;
  locked: boolean;
  onChange: (value: Record<string, string>) => void;
}> = ({ value, locked, onChange }) => {
  // 编辑时用数组，允许暂时有空行和重复的原文；保存时只留填完整的
  const [rows, setRows] = useState(() => Object.entries(value));
  const external = useRef(value);
  useEffect(() => {
    if (!sameJson(external.current, value)) {
      external.current = value;
      setRows(Object.entries(value));
    }
  }, [value]);
  const commit = (next: [string, string][]) => {
    setRows(next);
    const obj = Object.fromEntries(next.filter(([k, v]) => k.trim() && v.trim()).map(([k, v]) => [k.trim(), v.trim()]));
    external.current = obj;
    onChange(obj);
  };
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-label font-extrabold">读音纠正</span>
      {rows.map(([word, say], i) => (
        <div key={i} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] items-center gap-2">
          <Input
            aria-label="原文"
            value={word}
            placeholder="原文，如 单于"
            disabled={locked}
            onChange={(e) => commit(rows.map((r, j) => (j === i ? [e.target.value, r[1]] : r)))}
          />
          <Input
            aria-label="念法"
            value={say}
            placeholder="念法，如 蝉于"
            disabled={locked}
            onChange={(e) => commit(rows.map((r, j) => (j === i ? [r[0], e.target.value] : r)))}
          />
          <Button size="sm" disabled={locked} title="删除" onClick={() => commit(rows.filter((_, j) => j !== i))}>
            <Trash2 />
          </Button>
        </div>
      ))}
      <div>
        <Button size="sm" disabled={locked} onClick={() => setRows([...rows, ["", ""]])}>
          <Plus />
          添加一条
        </Button>
      </div>
      <Hint>念法用同音字或汉字写出来，例如「221年」念「二百二十一年」。字幕仍显示原文。</Hint>
    </div>
  );
};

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

const ChaptersCard: React.FC<{ chapters: Chapter[] }> = ({ chapters }) => {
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

const ScriptCard: React.FC<{
  detail: EpisodeDetail;
  locked: boolean;
  startOpen: boolean;
  onDirty: (dirty: boolean) => void;
  onSaved: (detail: EpisodeDetail) => void;
}> = ({ detail, locked, startOpen, onDirty, onSaved }) => {
  const original = detail.script ? scriptTitles(detail.script.name) : { title: detail.title, subtitle: detail.subtitle };
  const originalText = detail.script?.text ?? "";
  const [editing, setEditing] = useState(startOpen);
  const [title, setTitle] = useState(original.title);
  const [subtitle, setSubtitle] = useState(original.subtitle);
  const [text, setText] = useState(originalText);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const changed = text !== originalText || title !== original.title || subtitle !== original.subtitle;
  const changedRef = useRef(changed);
  changedRef.current = changed;
  // 外部（命令行或轮询）更新文案时，仅在本地没有未保存编辑时同步，避免冲掉正在输入的内容
  useEffect(() => {
    if (!changedRef.current) {
      setTitle(original.title);
      setSubtitle(original.subtitle);
      setText(originalText);
    }
  }, [original.title, original.subtitle, originalText]);
  useEffect(() => {
    onDirty(changed);
  }, [changed, onDirty]);
  useEffect(() => () => onDirty(false), [onDirty]);

  const save = async () => {
    setSaving(true);
    setError("");
    try {
      onSaved(await request<EpisodeDetail>(`/api/episodes/${detail.id}/script`, "PUT", { title, subtitle, text }));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const form = (
    <div className="flex flex-col gap-3">
      <div className="grid gap-4 md:grid-cols-2">
        <Field label="标题">
          <Input value={title} maxLength={60} disabled={locked} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <Field label="副标题（可不填）">
          <Input value={subtitle} maxLength={60} disabled={locked} onChange={(e) => setSubtitle(e.target.value)} />
        </Field>
      </div>
      <Field label="文案">
        <Textarea
          className="min-h-86 text-reading"
          rows={16}
          value={text}
          disabled={locked}
          onChange={(e) => setText(e.target.value)}
        />
      </Field>
      <Actions>
        <Button variant="primary" disabled={!changed || saving || locked} onClick={save}>
          {saving ? <Spinner /> : <Save />}
          {saving ? "保存中…" : "保存文案"}
        </Button>
        {changed ? (
          <Button
            disabled={saving}
            onClick={() => {
              setTitle(original.title);
              setSubtitle(original.subtitle);
              setText(originalText);
            }}
          >
            <Undo2 />
            放弃修改
          </Button>
        ) : null}
        {error ? <span className="text-danger-ink">{error}</span> : null}
      </Actions>
    </div>
  );

  if (startOpen) {
    return (
      <Card>
        <CardTitle>
          <FileText />
          文案
        </CardTitle>
        {detail.script ? form : <Alert tone="warn">找不到这一集的文案文件（texts/{detail.id}.标题.md）。</Alert>}
      </Card>
    );
  }
  return (
    <Card>
      <Disclosure title="文案" meta={detail.script?.name ?? "没有找到文案文件"}>
        <div className="flex flex-col gap-3">
          <Hint>修改文案保存后会自动重新配音，只合成改过的句子。</Hint>
          {editing ? (
            form
          ) : (
            <>
              <pre className="max-h-103 overflow-y-auto rounded-base border-2 border-ink bg-paper p-3 font-sans text-sm leading-[1.8] whitespace-pre-wrap">
                {originalText}
              </pre>
              <div>
                <Button size="sm" disabled={locked || !detail.script} onClick={() => setEditing(true)}>
                  <Pencil />
                  修改文案
                </Button>
              </div>
            </>
          )}
        </div>
      </Disclosure>
    </Card>
  );
};

/** 下载视频、纯音频、封面和字幕的文字链接 */
const DownloadLinks: React.FC<{ detail: EpisodeDetail }> = ({ detail }) => {
  const { video, audio, covers } = detail;
  if (!video) {
    return null;
  }
  const coverNames: Record<string, string> = { "-cover.jpg": "封面", "-cover-3x4.jpg": "封面 3:4", "-cover-1x1.jpg": "封面 1:1" };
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
        const label = coverNames[c.name.slice(detail.id.length)] ?? c.name;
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
const RevealButton: React.FC<{ episode: string; link?: boolean }> = ({ episode, link }) => {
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
