import { BookUser, Plus, Save, Trash, TriangleExclamationPoint, Undo2 } from "lucide-react";
import React, { useState } from "react";
import type { EpisodeSummary, Series, SeriesList, SeriesLook } from "./api";
import { errorText, request } from "./api";
import {
  Alert,
  Button,
  Card,
  CardTitle,
  Chip,
  Dialog,
  Disclosure,
  Field,
  Hint,
  Input,
  Lightbox,
  Page,
  PageHeader,
  Select,
  Spinner,
  Textarea,
} from "./components/ui";
import { navigate, useLeaveGuard, useSeriesList } from "./hooks";

const SHEET_NOTES = {
  none: "还没有定妆图",
  look: "定妆图是按改之前的外貌画的",
  style: "定妆图是按别的画风画的",
} as const;

/** 书名号：标题本身带了书名号就不再加 */
const quoted = (title: string) => `《${title.replace(/^《(.*)》$/, "$1")}》`;

const looksOf = (series: Series): Record<string, SeriesLook> =>
  Object.fromEntries(
    Object.entries(series.cast).map(([name, e]) => [name, { person: e.person, look: e.look, note: e.note }]),
  );

export const SeriesPage: React.FC<{ name?: string; episodes: EpisodeSummary[] }> = ({ name, episodes }) => {
  const { list, setList } = useSeriesList();
  // 保存后换一个 key，编辑区按保存后的内容重新开始
  const [version, setVersion] = useState(0);
  const [zoom, setZoom] = useState<{ url: string; alt: string } | null>(null);
  const current = list?.find((s) => s.name === name) ?? list?.[0] ?? null;

  return (
    <Page>
      <PageHeader
        title="系列角色库"
        subtitle="同一个系列的视频共用一个画风和一套人物造型，人物跨集长得一样。新建视频时选好系列，AI 写分镜会沿用库里的人物；出图时外貌设定一样的角色直接用库里的定妆图，不用重画。"
      />
      {list === null ? (
        <p className="text-muted">加载中…</p>
      ) : (
        <>
          {name && list.length && current?.name !== name ? <Alert tone="warn">找不到系列「{name}」。</Alert> : null}
          {list.length > 1 ? (
            <Field label="系列" nativeLabel={false} className="max-w-80">
              <Select
                value={current?.name ?? ""}
                items={list.map((s) => ({ value: s.name, label: `${s.name}（${Object.keys(s.cast).length} 个造型）` }))}
                onChange={(v) => navigate(`/series/${encodeURIComponent(v)}`)}
              />
            </Field>
          ) : null}
          {current ? (
            <SeriesEditor
              key={`${current.name}:${version}`}
              series={current}
              onZoom={(url, alt) => setZoom({ url, alt })}
              onSaved={(data) => {
                setList(data.series);
                setVersion((v) => v + 1);
              }}
            />
          ) : (
            <Card className="flex flex-col gap-2">
              <CardTitle className="mb-0">
                <BookUser />
                还没有系列
              </CardTitle>
              <ol className="flex list-decimal flex-col gap-1 pl-5">
                <li>新建视频时，在「系列」里选「新建系列…」，起个名字，例如「中国历史」。第一集写分镜时，它的画风就是系列的画风。</li>
                <li>出好图、人物满意后，在视频的「整体设置 → 角色表」里点「加入系列库」。</li>
                <li>之后同一个系列的视频写分镜时，库里有的人物直接沿用；换了年龄、身份的会新设计一个造型，长相参考库里的定妆图。</li>
              </ol>
            </Card>
          )}
          <NewSeries
            episodes={episodes}
            defaultOpen={list.length === 0}
            onCreated={(data, created) => {
              setList(data.series);
              navigate(`/series/${encodeURIComponent(created)}`);
            }}
          />
        </>
      )}
      {zoom ? <Lightbox url={zoom.url} alt={zoom.alt} onClose={() => setZoom(null)} /> : null}
    </Page>
  );
};

const SeriesEditor: React.FC<{
  series: Series;
  onSaved: (data: SeriesList) => void;
  onZoom: (url: string, alt: string) => void;
}> = ({ series, onSaved, onZoom }) => {
  const [style, setStyle] = useState(series.imageStyle);
  const [cast, setCast] = useState(() => looksOf(series));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [confirming, setConfirming] = useState(false);
  const removed = Object.keys(series.cast).filter((n) => !(n in cast));
  const edited = (n: string) => {
    const old = series.cast[n];
    const e = cast[n];
    return e.person !== old.person || e.look !== old.look || e.note !== old.note;
  };
  const dirty = style !== series.imageStyle || removed.length > 0 || Object.keys(cast).some(edited);
  useLeaveGuard(dirty);

  if (series.error) {
    return (
      <Alert tone="error">
        系列「{series.name}」的文件有问题：{series.error}。修好 public/series/{series.name}/series.json 后刷新这一页。
      </Alert>
    );
  }

  const save = async () => {
    setConfirming(false);
    setSaving(true);
    setError("");
    try {
      onSaved(await request<SeriesList>(`/api/series/${encodeURIComponent(series.name)}`, "PUT", { imageStyle: style, cast }));
    } catch (e) {
      setError(errorText(e));
      setSaving(false);
    }
  };

  // 按人物分组，组内是这个人物的各个造型；分组按保存过的人物名，改人物名时卡片不会跳来跳去
  const people = new Map<string, string[]>();
  for (const n of Object.keys(cast)) {
    const person = series.cast[n].person;
    people.set(person, [...(people.get(person) ?? []), n]);
  }

  return (
    <>
      <Card className="flex flex-col gap-4">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h2 className="text-xl">{series.name}</h2>
          <span className="text-muted">
            {people.size} 个人物，{Object.keys(cast).length} 个造型
          </span>
        </div>
        <p className="text-label">
          <span className="font-semibold text-muted">属于这个系列的视频：</span>
          {series.episodes.length ? (
            series.episodes.map((ep, i) => (
              <React.Fragment key={ep.id}>
                {i ? "、" : ""}
                <a href={`#/ep/${ep.id}`}>
                  {ep.id} {quoted(ep.title)}
                </a>
              </React.Fragment>
            ))
          ) : (
            <span className="text-muted">还没有（新建视频时在「系列」里选它）</span>
          )}
        </p>
        <Field
          label="画风"
          hint={
            style !== series.imageStyle && Object.keys(cast).length
              ? "改了画风：库里按原来画风画的定妆图不能直接用了，出图时会参考它们按新画风重画。已经做好的视频不受影响。"
              : "这个系列新写分镜的视频都用这个画风。"
          }
        >
          <Textarea
            rows={4}
            value={style}
            placeholder="还没有画风：加入这个系列的第一集写分镜时，用它的画风"
            onChange={(e) => setStyle(e.target.value)}
          />
        </Field>
      </Card>

      {Object.keys(cast).length || removed.length ? (
        [...people.entries()].map(([person, names]) => (
          <section key={person} className="flex flex-col gap-2.5">
            <h3 className="text-lg">{person}</h3>
            <div className="grid grid-cols-[repeat(auto-fill,minmax(380px,1fr))] gap-3">
              {names.map((n) => {
                const saved = series.cast[n];
                const state = cast[n].look !== saved.look && saved.sheet ? "look" : saved.sheetState;
                return (
                  <div key={n} className="flex gap-3 rounded-base border-2 border-ink bg-white p-3 shadow-brutal-sm">
                    {saved.sheet ? (
                      <button
                        type="button"
                        className="aspect-3/4 w-24 flex-none cursor-zoom-in self-start overflow-hidden rounded-sm border-2 border-ink bg-white"
                        onClick={() => onZoom(saved.sheet ?? "", n)}
                      >
                        <img src={saved.sheet} alt={n} loading="lazy" className="size-full object-cover" />
                      </button>
                    ) : (
                      <div className="grid aspect-3/4 w-24 flex-none place-items-center self-start rounded-sm border-2 border-dashed border-ink bg-paper p-1 text-center text-caption text-muted">
                        还没有定妆图
                      </div>
                    )}
                    <div className="flex min-w-0 flex-1 flex-col gap-2">
                      <div className="flex items-start gap-2">
                        <strong className="flex-1 pt-1 font-black">{n}</strong>
                        <Button
                          size="sm"
                          className="w-8 px-0"
                          aria-label={`从角色库删掉${n}`}
                          title="从角色库删掉（保存后生效）"
                          onClick={() => {
                            const next = { ...cast };
                            delete next[n];
                            setCast(next);
                          }}
                        >
                          <Trash />
                        </Button>
                      </div>
                      {state !== "ok" && state !== "none" ? (
                        <Chip tone="warn" className="self-start">
                          <TriangleExclamationPoint />
                          {SHEET_NOTES[state]}，出图时会参考它重画
                        </Chip>
                      ) : null}
                      <div className="grid gap-2 sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
                        <Field label="人物">
                          <Input
                            value={cast[n].person}
                            maxLength={20}
                            onChange={(e) => setCast({ ...cast, [n]: { ...cast[n], person: e.target.value } })}
                          />
                        </Field>
                        <Field label="说明">
                          <Input
                            value={cast[n].note}
                            maxLength={200}
                            placeholder="适用的时期、身份"
                            onChange={(e) => setCast({ ...cast, [n]: { ...cast[n], note: e.target.value } })}
                          />
                        </Field>
                      </div>
                      <Field label="外貌设定">
                        <Textarea
                          rows={3}
                          value={cast[n].look}
                          onChange={(e) => setCast({ ...cast, [n]: { ...cast[n], look: e.target.value } })}
                        />
                      </Field>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        ))
      ) : (
        <Hint>
          角色库是空的：在属于这个系列的视频里，打开「整体设置 → 角色表」，人物画得满意后点「加入系列库」。
        </Hint>
      )}
      <Hint>
        同一个人物的几个造型，「人物」要写成一样的：画新造型的定妆图时，会参考这个人物已有的定妆图，保持长相一致。「说明」写这个造型适用的时期、身份，AI
        写分镜时据此判断沿用哪个造型。
      </Hint>

      {dirty ? (
        <div className="fixed right-0 bottom-0 left-0 z-20 flex flex-wrap items-center gap-3 border-t-2 border-ink bg-main px-4 py-3 md:left-sidebar md:px-8">
          <span className="font-semibold">
            系列「{series.name}」有未保存的修改{removed.length ? `，保存后会删掉 ${removed.join("、")}` : ""}。
          </span>
          {error ? <span className="font-semibold text-danger-ink">{error}</span> : null}
          <span className="flex-1" />
          <Button
            disabled={saving}
            onClick={() => {
              setStyle(series.imageStyle);
              setCast(looksOf(series));
              setError("");
            }}
          >
            <Undo2 />
            放弃修改
          </Button>
          <Button variant="dark" disabled={saving} onClick={removed.length ? () => setConfirming(true) : save}>
            {saving ? <Spinner /> : <Save />}
            {saving ? "保存中…" : "保存修改"}
          </Button>
        </div>
      ) : null}
      {confirming ? (
        <Dialog
          title="从角色库删掉造型"
          onClose={() => setConfirming(false)}
          actions={
            <>
              <Button onClick={() => setConfirming(false)}>取消</Button>
              <Button variant="primary" onClick={save}>
                删掉并保存
              </Button>
            </>
          }
        >
          <p>
            {removed.join("、")} 会从系列「{series.name}」的角色库里删掉，连同定妆图。已经做好的视频不受影响，它们用的是自己文件夹里的定妆图。
          </p>
        </Dialog>
      ) : null}
    </>
  );
};

const NewSeries: React.FC<{
  episodes: EpisodeSummary[];
  defaultOpen: boolean;
  onCreated: (data: SeriesList, name: string) => void;
}> = ({ episodes, defaultOpen, onCreated }) => {
  const [name, setName] = useState("");
  const [from, setFrom] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const create = async () => {
    setBusy(true);
    setError("");
    try {
      const data = await request<SeriesList>("/api/series", "POST", { name, fromEpisode: from });
      setName("");
      setFrom("");
      onCreated(data, name.trim());
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <Disclosure title="新建系列" defaultOpen={defaultOpen}>
        <div className="flex flex-col gap-3">
          <Hint>也可以不在这里建：新建视频时在「系列」里选「新建系列…」，写分镜时自动新建，画风用那一集的。</Hint>
          <div className="grid gap-4 md:grid-cols-2">
            <Field label="系列名">
              <Input value={name} maxLength={20} placeholder="例如：中国历史" onChange={(e) => setName(e.target.value)} />
            </Field>
            <Field label="画风" nativeLabel={false}>
              <Select
                value={from}
                items={[
                  { value: "", label: "先空着，加入系列的第一集写分镜时定下来" },
                  ...episodes
                    .filter((ep) => ep.hasStyle)
                    .map((ep) => ({ value: ep.id, label: `用第 ${ep.id} 集${quoted(ep.title)}的画风` })),
                ]}
                onChange={setFrom}
              />
            </Field>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="primary" disabled={busy || !name.trim()} onClick={create}>
              {busy ? <Spinner /> : <Plus strokeWidth={3} />}
              新建系列
            </Button>
            {error ? <span className="text-danger-ink">{error}</span> : null}
          </div>
        </div>
      </Disclosure>
    </Card>
  );
};
