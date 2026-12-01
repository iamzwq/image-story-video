import { BookUser, Check, ChevronRight, Menu, Play, Plus, Settings, X } from "lucide-react";
import React, { useCallback, useEffect, useState } from "react";
import type { EpisodeList, EpisodeSummary, Ready } from "./api";
import { formatDuration, isActive, request } from "./api";
import { Alert, Button, buttonClass, Card, Checkbox, Input, Page, PageHeader } from "./components/ui";
import { EpisodePage } from "./EpisodePage";
import { navigate, usePageRefresh, useRoute, useStoredState } from "./hooks";
import { cn } from "./lib/cn";
import { NewEpisodePage } from "./NewEpisodePage";
import { SeriesPage } from "./SeriesPage";
import { SettingsPage } from "./SettingsPage";
import { SettingsLink, StageBadge } from "./ui";

const navItem = (active: boolean) =>
  cn(
    "flex items-center gap-2.5 rounded-base border-2 border-ink px-2 py-1.5 font-normal text-ink no-underline transition-[background-color,box-shadow,translate] duration-100 motion-reduce:transition-none",
    active
      ? "bg-main shadow-brutal hover:bg-main"
      : "bg-paper hover:-translate-x-px hover:-translate-y-px hover:bg-main-soft hover:shadow-brutal-sm",
  );

const navId = "min-w-10 flex-none rounded-sm border-2 border-ink bg-white px-1 text-center font-mono text-caption font-bold";

// 视频多于这么多个时，侧栏显示搜索框和「隐藏已完成的」
const FILTER_MIN = 8;

/** 按系列分组：系列按第一集的编号排，不属于系列的（name 为空）放在最后 */
const groupBySeries = (episodes: EpisodeSummary[]) => {
  const groups = new Map<string, EpisodeSummary[]>();
  for (const ep of episodes) {
    groups.set(ep.series, [...(groups.get(ep.series) ?? []), ep]);
  }
  return [...groups.entries()]
    .map(([name, items]) => ({ name, items }))
    .sort((a, b) => Number(a.name === "") - Number(b.name === ""));
};

const matches = (ep: EpisodeSummary, query: string) => {
  const q = query.trim().toLowerCase();
  return !q || [ep.id, ep.title, ep.subtitle, ep.series].some((s) => s.toLowerCase().includes(q));
};

const EpisodeNav: React.FC<{ episodes: EpisodeSummary[]; activeId: string | null }> = ({ episodes, activeId }) => {
  const [query, setQuery] = useState("");
  const [hideDone, setHideDone] = useStoredState("nav.hideDone", false);
  const [collapsed, setCollapsed] = useStoredState<string[]>("nav.collapsed", []);
  const filtering = episodes.length > FILTER_MIN;
  const shown = filtering
    ? episodes.filter((ep) => matches(ep, query) && !(hideDone && ep.stage === "done" && !isActive(ep.job)))
    : episodes;
  const groups = groupBySeries(shown);
  const grouped = groups.some((g) => g.name !== "");
  const searching = filtering && query.trim() !== "";

  return (
    <>
      {filtering ? (
        <div className="flex flex-col gap-2" data-keep-menu>
          <Input
            type="search"
            aria-label="搜索视频"
            placeholder="搜索标题、集数、系列"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <Checkbox checked={hideDone} onChange={setHideDone} className="px-1 text-label">
            隐藏已完成的
          </Checkbox>
        </div>
      ) : null}
      <nav aria-label="我的视频" className="-mx-1 flex flex-1 flex-col gap-2.5 overflow-y-auto px-1 pt-1 pr-2 pb-2">
        {episodes.length ? (
          <div className="flex items-baseline justify-between px-2 pb-1 text-xs font-extrabold tracking-wider text-muted">
            我的视频
            {shown.length !== episodes.length ? (
              <span className="font-mono font-semibold">
                {shown.length}/{episodes.length}
              </span>
            ) : null}
          </div>
        ) : null}
        {groups.map((g) => {
          // 搜索时展开所有分组，免得找到的视频藏在收起的分组里
          const open = !grouped || searching || !collapsed.includes(g.name);
          return (
            <div key={g.name} className="flex flex-col gap-2.5">
              {grouped ? (
                <button
                  type="button"
                  data-keep-menu
                  aria-expanded={open}
                  onClick={() => setCollapsed(open ? [...collapsed, g.name] : collapsed.filter((n) => n !== g.name))}
                  className="flex cursor-pointer items-center gap-1.5 rounded-sm px-1 text-left text-xs font-extrabold text-muted outline-hidden hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
                >
                  <ChevronRight
                    className={cn("size-3.5 flex-none transition-transform duration-150", open && "rotate-90")}
                    strokeWidth={3}
                  />
                  <span className="min-w-0 truncate">{g.name || "未归入系列"}</span>
                  <span className="ml-auto font-mono font-semibold">{g.items.length}</span>
                </button>
              ) : null}
              {open
                ? g.items.map((ep) => (
                    <a key={ep.id} href={`#/ep/${ep.id}`} className={navItem(ep.id === activeId)}>
                      <span className={navId}>{ep.id}</span>
                      <span className="flex min-w-0 flex-col items-start gap-1">
                        <span className="max-w-full truncate font-semibold">{ep.title}</span>
                        <StageBadge episode={ep} />
                      </span>
                    </a>
                  ))
                : null}
            </div>
          );
        })}
        {episodes.length && !shown.length ? <p className="px-2 text-label text-muted">没有符合条件的视频</p> : null}
      </nav>
    </>
  );
};

export const App: React.FC = () => {
  const route = useRoute();
  const [list, setList] = useState<EpisodeList | null>(null);
  const [offline, setOffline] = useState(false);
  // 窄屏时侧栏收成顶栏，点菜单按钮才展开视频列表
  const [menuOpen, setMenuOpen] = useState(false);

  const refresh = useCallback(() => {
    request<EpisodeList>("/api/episodes")
      .then((data) => {
        setList(data);
        setOffline(false);
      })
      .catch(() => setOffline(true));
  }, []);
  useEffect(refresh, [refresh, route]);
  // 有任务在运行时才定时刷新（页面在后台时不刷新），回到这一页时刷新一次
  usePageRefresh(refresh, list?.episodes.some((ep) => isActive(ep.job)) ? 4000 : null);

  const ready = list?.ready ?? null;
  const setupMissing = ready !== null && (!ready.llm || !ready.image);

  return (
    <div className="grid min-h-dvh md:grid-cols-[var(--spacing-sidebar)_minmax(0,1fr)]">
      {/* 网址用 # 做路由，不能用 href="#main"，所以点了之后直接把焦点移到正文 */}
      <Button
        variant="dark"
        className="fixed top-3 left-3 z-50 -translate-y-24 focus-visible:translate-y-0"
        onClick={() => document.getElementById("main")?.focus()}
      >
        跳到正文
      </Button>
      <aside className="flex flex-col gap-4 border-ink bg-white px-3 py-5 max-md:border-b-2 max-md:py-3 md:sticky md:top-0 md:h-dvh md:border-r-2">
        <div className="flex items-center justify-between gap-3">
          <a className="flex items-center gap-2.5 px-1.5 text-base font-black text-ink no-underline hover:bg-transparent" href="#/">
            <span className="grid size-8 -rotate-6 place-items-center rounded-base border-2 border-ink bg-ink text-main shadow-brutal-sm">
              <Play className="size-4 fill-current" />
            </span>
            图文口播视频
          </a>
          <Button
            className="md:hidden"
            aria-expanded={menuOpen}
            aria-controls="site-menu"
            onClick={() => setMenuOpen(!menuOpen)}
          >
            {menuOpen ? <X strokeWidth={3} /> : <Menu strokeWidth={3} />}
            {menuOpen ? "收起" : "菜单"}
          </Button>
        </div>
        <div
          id="site-menu"
          className={cn("flex min-h-0 flex-1 flex-col gap-4", !menuOpen && "max-md:hidden")}
          onClick={(e) => {
            const target = e.target as HTMLElement;
            // 点了链接或按钮就收起菜单；搜索、筛选、展开分组时不收
            if (target.closest("a, button") && !target.closest("[data-keep-menu]")) {
              setMenuOpen(false);
            }
          }}
        >
          <Button variant="primary" block onClick={() => navigate("/new")}>
            <Plus strokeWidth={3} />
            新建视频
          </Button>
          <EpisodeNav episodes={list?.episodes ?? []} activeId={route.page === "episode" ? route.id : null} />
          <div className="flex flex-col gap-2.5 border-t-2 border-ink pt-3">
            <a href="#/series" className={navItem(route.page === "series")}>
              <span className="flex w-10 flex-none justify-center">
                <span className="grid size-7 place-items-center rounded-base border-2 border-ink bg-white shadow-brutal-sm">
                  <BookUser className="size-4" strokeWidth={2.5} />
                </span>
              </span>
              <span className="font-semibold">系列角色库</span>
            </a>
            <a href="#/settings" className={cn(navItem(route.page === "settings"), "group")}>
              <span className="flex w-10 flex-none justify-center">
                <span className="grid size-7 place-items-center rounded-base border-2 border-ink bg-white shadow-brutal-sm">
                  <Settings
                    className="size-4 transition-transform duration-300 motion-safe:group-hover:rotate-90"
                    strokeWidth={2.5}
                  />
                </span>
              </span>
              <span className="font-semibold">设置</span>
              {setupMissing ? (
                <span className="ml-auto size-3 rounded-full border-2 border-ink bg-warn" title="还有设置没填" />
              ) : null}
            </a>
          </div>
        </div>
      </aside>
      <main id="main" tabIndex={-1} className="flex min-w-0 flex-col gap-4 px-4 pt-5 pb-28 outline-hidden md:px-8 md:pt-7">
        {offline ? <Alert tone="error">连不上网页后台：请确认运行 npm run web 的终端窗口还开着。</Alert> : null}
        {ready?.ffmpeg === false ? (
          <Alert tone="error">
            没有找到 FFmpeg，配音、出图和导出都没法运行。在运行 npm run web 的终端里按 Ctrl+C 停止，再重新运行 npm run web，会提示帮你安装。
          </Alert>
        ) : null}
        {route.page === "settings" ? (
          <SettingsPage onSaved={refresh} />
        ) : route.page === "new" ? (
          <NewEpisodePage ready={ready} onCreated={refresh} />
        ) : route.page === "series" ? (
          <SeriesPage name={route.name} episodes={list?.episodes ?? []} />
        ) : route.page === "episode" ? (
          <EpisodePage key={route.id} id={route.id} ready={ready} onChanged={refresh} />
        ) : (
          <Home list={list} ready={ready} />
        )}
      </main>
    </div>
  );
};

const STEP_COLORS = ["bg-main", "bg-pink", "bg-info", "bg-ok"];

const Home: React.FC<{ list: EpisodeList | null; ready: Ready | null }> = ({ list, ready }) => {
  const settingsDone = Boolean(ready?.llm && ready.image);
  const steps: { title: string; body: React.ReactNode; done?: boolean }[] = [
    {
      title: "填写设置",
      done: settingsDone,
      body: (
        <>
          大模型负责写分镜，生图平台负责画插画。
          {ready && !settingsDone ? (
            <>
              {" "}
              <SettingsLink />
            </>
          ) : (
            " 已经填好了。"
          )}
        </>
      ),
    },
    { title: "新建视频", body: "粘贴文案，选好配音和画面比例。" },
    { title: "写分镜、出图", body: "AI 把文案分成一个个画面并写好提示词；先试画几张看画风，满意再全部生成。" },
    { title: "预览、导出", body: "在网页里直接预览，满意后导出 MP4 和封面。" },
  ];
  return (
    <Page>
      <PageHeader
        title={
          <>
            把一篇文案做成
            <span className="mx-1 inline-block -rotate-2 rounded-base border-2 border-ink bg-main px-2 shadow-brutal-sm">
              短视频
            </span>
          </>
        }
        subtitle="AI 配音 + AI 插画 + 字幕，自动排好时间线，导出竖屏或横屏 MP4 和封面。"
      />
      <Card>
        <ol className="mb-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {steps.map((s, i) => (
            <li key={s.title} className="flex flex-col gap-1.5 rounded-base border-2 border-ink bg-paper p-3.5">
              <span
                className={cn(
                  "grid size-8 place-items-center rounded-base border-2 border-ink text-sm font-black shadow-brutal-sm",
                  s.done ? "bg-ok" : STEP_COLORS[i],
                )}
              >
                {s.done ? <Check className="size-4" strokeWidth={3.5} /> : i + 1}
              </span>
              <strong className="mt-1 text-reading leading-normal font-black">{s.title}</strong>
              <span className="text-muted">{s.body}</span>
            </li>
          ))}
        </ol>
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary" onClick={() => navigate("/new")}>
            <Plus strokeWidth={3} />
            新建视频
          </Button>
          <a className={buttonClass()} href="#/settings">
            <Settings />
            设置
          </a>
        </div>
      </Card>
      {list?.episodes.length ? (
        <section className="grid grid-cols-[repeat(auto-fill,minmax(180px,1fr))] gap-5">
          {list.episodes.map((ep) => (
            <a
              key={ep.id}
              href={`#/ep/${ep.id}`}
              className="group overflow-hidden rounded-base border-2 border-ink bg-white font-normal text-ink no-underline shadow-brutal transition-[translate,box-shadow] duration-100 motion-reduce:transition-none hover:translate-x-[2px] hover:translate-y-[2px] hover:bg-white hover:shadow-brutal-sm"
            >
              {ep.cover ? (
                <img
                  src={ep.cover.url}
                  alt=""
                  loading="lazy"
                  className="aspect-9/16 max-h-74 w-full border-b-2 border-ink bg-ink object-cover"
                />
              ) : (
                <div className="grid aspect-9/16 max-h-74 w-full place-items-center border-b-2 border-ink bg-main font-mono text-4xl font-black">
                  {ep.id}
                </div>
              )}
              <div className="flex flex-col items-start gap-1 px-3 pt-2.5 pb-3">
                <strong className="font-black">{ep.title}</strong>
                <span className="text-xs text-muted">
                  第 {ep.id} 集{ep.duration ? ` · ${formatDuration(ep.duration)}` : ""}
                </span>
                <StageBadge episode={ep} />
              </div>
            </a>
          ))}
        </section>
      ) : null}
    </Page>
  );
};
