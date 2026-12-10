import { ArrowRight, Volume2 } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import type { Noise } from "../../src/config";
import type { Ambience, EpisodeSummary } from "./api";
import { isActive } from "./api";
import { Badge, Button, Field, Hint, Segmented, Select, Spinner } from "./components/ui";
import { cn } from "./lib/cn";
import { DEFAULT_AMBIENCE, LEVELS, NOISE_NOTE, NOISES, RATES, rateLabel, STAGES, voiceLabel, VOICES } from "./constants";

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
  return <Badge tone={stage.tone}>{stage.label}</Badge>;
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

  const voices = VOICES.map((v) => ({ value: v.id, label: voiceLabel(v) }));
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

/** 选项里没有当前值（手改过 episode.json）时补一个，免得什么都没选中 */
const withCurrent = (options: { value: string; label: string }[], value: string, label: string) =>
  options.some((o) => o.value === value) ? options : [...options, { value, label }];

/** 氛围声：种类和音量 */
export const AmbienceFields: React.FC<{
  ambience: Ambience;
  disabled?: boolean;
  onChange: (ambience: Ambience) => void;
}> = ({ ambience, disabled, onChange }) => {
  const level = ambience?.level ?? DEFAULT_AMBIENCE.level;
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-label font-extrabold">氛围声</span>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Segmented
          label="氛围声"
          value={ambience?.noise ?? "none"}
          disabled={disabled}
          options={NOISES.map((n) => ({ value: n.value, label: n.label }))}
          onChange={(v) => onChange(v === "none" ? null : { noise: v as Noise, level })}
        />
        {ambience ? (
          <Segmented
            label="氛围声音量"
            size="sm"
            value={String(level)}
            disabled={disabled}
            options={withCurrent(
              LEVELS.map((l) => ({ value: String(l.value), label: l.label })),
              String(level),
              `${level} LU`,
            )}
            onChange={(v) => onChange({ ...ambience, level: Number(v) })}
          />
        ) : null}
      </div>
      <Hint>{NOISE_NOTE}</Hint>
    </div>
  );
};
