import { AudioLines, Check, Clapperboard, ImagePlus, Palette, Play, RefreshCw, Save, Sparkles, Undo2, Zap } from "lucide-react";
import React, { Suspense, useCallback, useEffect, useState } from "react";
import type { EpisodeDetail, EpisodeSettings, JobKind, Ready } from "./api";
import { errorCode, errorText, isActive, request } from "./api";
import { Alert, Button, Card, CardTitle, Dialog, Hint, Lightbox, Page, PageHeader, Spinner } from "./components/ui";
import { ChaptersCard } from "./episode/ChaptersCard";
import { DownloadLinks, RevealButton } from "./episode/Outputs";
import { PictureCard, pictureFieldsChanged } from "./episode/PictureCard";
import { ScriptCard } from "./episode/ScriptCard";
import { SoundCard } from "./episode/SoundCard";
import { Actions, StepCard } from "./episode/StepCard";
import { takeFlash, useLeaveGuard, usePageRefresh } from "./hooks";
import { JobPanel } from "./JobPanel";
import { cn } from "./lib/cn";
import { formatDuration, formatSize, formatTime } from "./lib/format";
import { sameJson } from "./lib/json";
import { SettingsLink } from "./ui";

const Preview = React.lazy(() => import("./Preview").then((m) => ({ default: m.Preview })));

type Notice = { tone: "ok" | "warn" | "error"; text: string; code?: string };
type DialogState =
  | { kind: "confirm"; title: string; body: React.ReactNode; action: string; run: () => void }
  | { kind: "zoom"; url: string; alt?: string };

const STEPS = ["文案", "AI 准备", "出图", "导出"];
const STEP_INDEX = { script: 1, image: 2, ready: 3, done: 4 };
// 导出速度：画面静止，ffmpeg 编码约 15 倍速，再加上渲染背景和封面的半分钟
const exportMinutes = (seconds: number) => Math.max(1, Math.round(seconds / 15 / 60 + 0.5));


export const EpisodePage: React.FC<{ id: string; ready: Ready | null; onChanged: () => void }> = ({
  id,
  ready,
  onChanged,
}) => {
  const [detail, setDetail] = useState<EpisodeDetail | null>(null);
  const [loadError, setLoadError] = useState("");
  // 网页上改了、还没保存的设置；null 是没改过。和保存的一样时也算没改，显示的就是后台的最新设置
  const [edits, setEdits] = useState<EpisodeSettings | null>(null);
  const [scriptDirty, setScriptDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(() => {
    const flash = takeFlash();
    return flash ? { tone: "warn", text: flash } : null;
  });
  const [dialog, setDialog] = useState<DialogState | null>(null);

  const load = useCallback(async () => {
    try {
      setDetail(await request<EpisodeDetail>(`/api/episodes/${id}`));
      setLoadError("");
    } catch (e) {
      setLoadError(errorText(e));
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);
  const busy = isActive(detail?.job);
  const saved = detail?.episode ?? null;
  const dirty = edits !== null && !sameJson(edits, saved);
  const draft = dirty ? edits : saved;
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

  const jobsBlocked = busy || dirty || scriptDirty;
  const step = STEP_INDEX[detail.stage];
  const price = ready?.imagePrice ? `约 ${ready.imagePrice.toFixed(2)} 元` : "";

  const startJob = async (kind: JobKind) => {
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

  const confirm = (title: string, body: React.ReactNode, action: string, kind: JobKind) =>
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
    if (draft) {
      setEdits(fn(draft));
    }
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
      await load();
      setEdits(null);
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

  const discard = () => setEdits(null);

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
                locked={busy}
                jobsBlocked={jobsBlocked}
                canDraw={Boolean(ready?.image)}
                onUpdate={update}
                onDraw={drawImage}
                onZoom={(url) => setDialog({ kind: "zoom", url, alt: draft.visual || "画面" })}
              />
              <SoundCard draft={draft} locked={busy} onUpdate={update} />
            </>
          ) : null}
          <ScriptCard
            detail={detail}
            locked={busy}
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
          <Button variant="dark" disabled={saving || busy} onClick={save}>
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

