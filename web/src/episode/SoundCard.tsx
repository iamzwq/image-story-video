import { Plus, Trash2 } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import type { EpisodeSettings } from "../api";
import { Button, Card, Disclosure, Hint, Input, Segmented } from "../components/ui";
import { DEFAULT_OPTIONS, PACES } from "../constants";
import { sameJson } from "../lib/json";
import { AmbienceFields, VoicePicker, withCurrent } from "../ui";
import type { Update } from "./types";

/** 配音：音色语速、停顿、氛围声、读音纠正 */
export const SoundCard: React.FC<{ draft: EpisodeSettings; locked: boolean; onUpdate: Update }> = ({
  draft,
  locked,
  onUpdate,
}) => {
  const pauses = draft.pauses ?? {};
  const pace =
    PACES.find((p) => (["line", "paragraph", "chapter"] as const).every((k) => (pauses[k] ?? -1) === p.pauses[k]))
      ?.value ?? "custom";
  const paceOptions = withCurrent(
    PACES.map((p) => ({ value: p.value, label: p.label })),
    pace,
    "自定义",
  );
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
