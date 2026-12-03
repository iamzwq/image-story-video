import { ArrowRight, Volume2 } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import type { EpisodeSummary, StoryboardOptions } from "./api";
import { isActive } from "./api";
import { Badge, Button, Field, Hint, Input, Segmented, Select, Spinner } from "./components/ui";
import { cn } from "./lib/cn";
import { ASPECTS, RATES, rateLabel, STAGES, VOICES } from "./constants";
import { useSeriesList } from "./hooks";

/** 「去设置 →」链接 */
export const SettingsLink: React.FC<{ onClick?: () => void }> = ({ onClick }) => (
  <a href="#/settings" onClick={onClick} className="inline-flex items-center gap-0.5 whitespace-nowrap">
    去设置
    <ArrowRight className="size-3.5" strokeWidth={2.5} />
  </a>
);

export const StageBadge: React.FC<{ episode: EpisodeSummary }> = ({ episode }) => {
  if (isActive(episode.job)) {
    return (
      <Badge tone="info">
        <Spinner />
        {episode.job?.status === "queued" ? "排队中" : episode.job?.title}
      </Badge>
    );
  }
  const stage = STAGES[episode.stage];
  const { need, have } = episode.imageCount;
  return (
    <Badge tone={stage.tone}>
      {stage.label}
      {episode.stage === "images" ? ` ${have}/${need}` : ""}
    </Badge>
  );
};

/** 配音音色、语速，带试听。compact：放在窄栏或弹窗里时音色单独占一行 */
export const VoicePicker: React.FC<{
  voice: string;
  rate: string;
  disabled?: boolean;
  compact?: boolean;
  onChange: (voice: string, rate: string) => void;
}> = ({ voice, rate, disabled, compact, onChange }) => {
  const [state, setState] = useState<"idle" | "loading" | "playing">("idle");
  const [error, setError] = useState("");
  const audio = useRef<HTMLAudioElement | null>(null);
  useEffect(() => () => audio.current?.pause(), []);

  const play = () => {
    audio.current?.pause();
    setError("");
    setState("loading");
    const a = new Audio(`/api/voice-sample?voice=${encodeURIComponent(voice)}&rate=${encodeURIComponent(rate)}`);
    audio.current = a;
    a.onplaying = () => setState("playing");
    a.onended = () => setState("idle");
    a.onerror = () => {
      setState("idle");
      setError("试听失败：配音服务需要联网，稍后再试");
    };
    a.play().catch(() => undefined);
  };

  const voices = VOICES.map((v) => ({ value: v.id, label: `${v.name}：${v.note}` }));
  if (!VOICES.some((v) => v.id === voice)) {
    voices.push({ value: voice, label: voice });
  }
  const rates = RATES.map((r) => ({ value: r, label: rateLabel(r) }));
  if (!RATES.includes(rate)) {
    rates.push({ value: rate, label: rate });
  }

  return (
    <div
      className={cn(
        "grid items-end gap-2.5",
        compact
          ? "grid-cols-[minmax(0,1fr)_auto] [&>:first-child]:col-span-full"
          : "grid-cols-[minmax(0,1fr)_auto] md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_auto] max-md:[&>:first-child]:col-span-full",
      )}
    >
      <Field label="配音音色" nativeLabel={false}>
        <Select value={voice} items={voices} disabled={disabled} onChange={(v) => onChange(v, rate)} />
      </Field>
      <Field label="语速" nativeLabel={false}>
        <Select value={rate} items={rates} disabled={disabled} onChange={(r) => onChange(voice, r)} />
      </Field>
      <Button onClick={play} disabled={state !== "idle"} className="h-11">
        {state === "idle" ? <Volume2 /> : <Spinner />}
        {state === "loading" ? "生成试听…" : state === "playing" ? "播放中…" : "试听"}
      </Button>
      {error ? <span className="col-span-full text-xs text-danger-ink">{error}</span> : null}
    </div>
  );
};

const NEW_SERIES = "\u0000new";

/** 选这一集属于哪个系列：不属于系列、已有的系列，或者新建一个（输入名字） */
export const SeriesPicker: React.FC<{
  value: string;
  disabled?: boolean;
  hint?: React.ReactNode;
  onChange: (value: string) => void;
}> = ({ value, disabled, hint, onChange }) => {
  const { list } = useSeriesList();
  const [creating, setCreating] = useState(false);
  // 还没读到系列列表时，先把当前的系列当作已有的显示
  const names = list?.map((s) => s.name) ?? (value ? [value] : []);
  const isNew = creating || (value !== "" && !names.includes(value));
  return (
    <div className="flex flex-col gap-1.5">
      <div className="grid items-start gap-2.5 sm:grid-cols-2">
        <Field label="系列" nativeLabel={false}>
          <Select
            value={isNew ? NEW_SERIES : value}
            disabled={disabled}
            items={[
              { value: "", label: "不属于系列" },
              ...names.map((n) => ({ value: n, label: n })),
              { value: NEW_SERIES, label: "新建系列…" },
            ]}
            onChange={(v) => {
              setCreating(v === NEW_SERIES);
              onChange(v === NEW_SERIES ? "" : v);
            }}
          />
        </Field>
        {isNew ? (
          <Field label="新系列的名字">
            <Input
              value={value}
              maxLength={20}
              placeholder="例如：中国历史"
              disabled={disabled}
              autoFocus={creating && !value}
              onChange={(e) => onChange(e.target.value)}
            />
          </Field>
        ) : null}
      </div>
      {hint ? <Hint>{hint}</Hint> : null}
    </div>
  );
};

/** 新写分镜时的选项：音色、语速、画面形式、画面比例、图片张数、系列 */
export const StoryboardOptionsForm: React.FC<{
  value: StoryboardOptions;
  disabled?: boolean;
  compact?: boolean;
  onChange: (value: StoryboardOptions) => void;
}> = ({ value, disabled, compact, onChange }) => (
  <div className="flex flex-col gap-4">
    <VoicePicker
      voice={value.voice}
      rate={value.rate}
      disabled={disabled}
      compact={compact}
      onChange={(voice, rate) => onChange({ ...value, voice, rate })}
    />
    <div className="flex flex-col gap-1.5">
      <span className="text-label font-extrabold">画面形式</span>
      <Segmented
        label="画面形式"
        value={value.scroll ? "scroll" : "scenes"}
        disabled={disabled}
        options={[
          { value: "scenes", label: "逐张切换" },
          { value: "scroll", label: "横向长卷（省钱）" },
        ]}
        onChange={(mode) => onChange({ ...value, scroll: mode === "scroll" })}
      />
      <Hint>
        {value.scroll
          ? "横屏 16:9。各张图从左到右拼成一幅长卷，镜头沿长卷缓慢横移；图少（约每 30 秒一张）、不画定妆图，一集出图约 1–2 元"
          : "每 5–10 秒换一张图，镜头缓慢推拉"}
      </Hint>
    </div>
    {value.scroll ? null : (
      <Field label="画面比例" nativeLabel={false}>
        <Segmented
          label="画面比例"
          value={value.aspect}
          disabled={disabled}
          options={ASPECTS.map((a) => ({ value: a.id, label: a.label, title: a.note }))}
          onChange={(aspect) => onChange({ ...value, aspect })}
        />
      </Field>
    )}
    <div className="flex flex-col gap-1.5">
      <span className="text-label font-extrabold">图片张数</span>
      <div className="flex flex-wrap items-center gap-2.5">
        <Segmented
          label="图片张数"
          value={value.images === null ? "auto" : "fixed"}
          disabled={disabled}
          options={[
            { value: "auto", label: value.scroll ? "自动（约每 30 秒一张）" : "自动（每 5–10 秒一张）" },
            { value: "fixed", label: "指定张数" },
          ]}
          onChange={(mode) => onChange({ ...value, images: mode === "auto" ? null : (value.images ?? (value.scroll ? 10 : 20)) })}
        />
        {value.images !== null ? (
          <Input
            aria-label="图片张数"
            className="w-24"
            type="number"
            min={1}
            max={500}
            value={value.images}
            disabled={disabled}
            onChange={(e) => onChange({ ...value, images: Math.max(1, Number(e.target.value) || 1) })}
          />
        ) : null}
      </div>
      <Hint>
        {value.scroll
          ? "张数越多，长卷越长、换图越勤；开场和每一章至少 1 张"
          : "指定张数可以省钱，每张图对应一段较长的台词；开场和每一章至少 1 张，7 分钟的视频建议不少于 15 张"}
      </Hint>
    </div>
    <SeriesPicker
      value={value.series}
      disabled={disabled}
      onChange={(series) => onChange({ ...value, series })}
      hint="做一个系列的视频时选：画风自动统一，新角色出图时自动存进角色库，跨集重逢的人物自动保持长相一致"
    />
  </div>
);

/** 出图费用上限输入框，单位元 */
export const CostLimit: React.FC<{
  value: number;
  onChange: (value: number) => void;
  label: string;
  note?: React.ReactNode;
}> = ({ value, onChange, label, note }) => (
  <label className="flex flex-wrap items-center gap-2 font-semibold">
    {label}
    <Input
      className="w-20"
      type="number"
      min={1}
      value={value}
      onChange={(e) => onChange(Math.max(1, Number(e.target.value) || 1))}
    />
    元{note ? <span className="font-normal text-muted">{note}</span> : null}
  </label>
);
