import { FileText, Pencil, Save, Undo2 } from "lucide-react";
import React, { useEffect, useState } from "react";
import type { EpisodeDetail } from "../api";
import { errorText, request } from "../api";
import { Alert, Button, Card, CardTitle, Disclosure, Field, Hint, Input, Spinner, Textarea } from "../components/ui";
import { sameJson } from "../lib/json";
import { Actions } from "./StepCard";

type ScriptForm = { title: string; subtitle: string; text: string };

export const ScriptCard: React.FC<{
  detail: EpisodeDetail;
  locked: boolean;
  startOpen: boolean;
  onDirty: (dirty: boolean) => void;
  onSaved: (detail: EpisodeDetail) => void;
}> = ({ detail, locked, startOpen, onDirty, onSaved }) => {
  // 标题、副标题是后台按文案文件名拆出来的（core/script_text.py 的 titles_from_filename）
  const original: ScriptForm = { title: detail.title, subtitle: detail.subtitle, text: detail.script?.text ?? "" };
  const [editing, setEditing] = useState(startOpen);
  // 改了还没保存的内容；没改时（或改回原样时）显示后台的最新文案，命令行或轮询更新了文案也能看到
  const [edits, setEdits] = useState<ScriptForm | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const changed = edits !== null && !sameJson(edits, original);
  const { title, subtitle, text } = changed ? edits : original;
  const edit = (patch: Partial<ScriptForm>) => setEdits({ title, subtitle, text, ...patch });
  useEffect(() => {
    onDirty(changed);
  }, [changed, onDirty]);
  useEffect(() => () => onDirty(false), [onDirty]);

  const save = async () => {
    setSaving(true);
    setError("");
    try {
      onSaved(await request<EpisodeDetail>(`/api/episodes/${detail.id}/script`, "PUT", { title, subtitle, text }));
      setEdits(null);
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
          <Input value={title} maxLength={60} disabled={locked} onChange={(e) => edit({ title: e.target.value })} />
        </Field>
        <Field label="副标题（可不填）">
          <Input value={subtitle} maxLength={60} disabled={locked} onChange={(e) => edit({ subtitle: e.target.value })} />
        </Field>
      </div>
      <Field label="文案">
        <Textarea
          className="min-h-86 text-reading"
          rows={16}
          value={text}
          disabled={locked}
          onChange={(e) => edit({ text: e.target.value })}
        />
      </Field>
      <Actions>
        <Button variant="primary" disabled={!changed || saving || locked} onClick={save}>
          {saving ? <Spinner /> : <Save />}
          {saving ? "保存中…" : "保存文案"}
        </Button>
        {changed ? (
          <Button disabled={saving} onClick={() => setEdits(null)}>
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
                {original.text}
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
