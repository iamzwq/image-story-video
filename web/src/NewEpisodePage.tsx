import { AudioLines, Clapperboard, FileText, FileUp, Save, Sparkles, Zap } from "lucide-react";
import React, { useRef, useState } from "react";
import type { EpisodeSummary, JobKind, Ready, SoundOptions } from "./api";
import { errorText, request } from "./api";
import {
  Alert,
  Button,
  Card,
  CardTitle,
  Disclosure,
  Field,
  Input,
  Page,
  PageHeader,
  Radio,
  RadioGroup,
  Spinner,
  Textarea,
} from "./components/ui";
import { DEFAULT_OPTIONS } from "./constants";
import { navigate, setFlash, useLeaveGuard } from "./hooks";
import { formatElapsed, speakableChars, speechSeconds } from "./lib/format";
import { AmbienceFields, SettingsLink, VoicePicker } from "./ui";

type Mode = Extract<JobKind, "prepare" | "make">;

export const NewEpisodePage: React.FC<{ ready: Ready | null; onCreated: () => void }> = ({ ready, onCreated }) => {
  const [title, setTitle] = useState("");
  const [subtitle, setSubtitle] = useState("");
  const [text, setText] = useState("");
  const [options, setOptions] = useState<SoundOptions>(DEFAULT_OPTIONS);
  // 默认一键生成；还不能出图时自动退回「先 AI 准备」
  const [mode, setMode] = useState<Mode>("make");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const created = useRef(false);
  const fileInput = useRef<HTMLInputElement>(null);
  useLeaveGuard(Boolean(title.trim() || subtitle.trim() || text.trim()), () => created.current);

  const importFile = async (file: File) => {
    setText((await file.text()).replace(/\r\n?/g, "\n"));
    if (!title.trim()) {
      // 和后台拆文案文件名的规则一样（core/script_text.py 的 titles_from_filename）：第一个「——」后面都是副标题
      const name = file.name.replace(/\.(md|markdown|txt)$/i, "").replace(/^\d+[.\s_-]*/, "");
      const cut = name.indexOf("——");
      setTitle((cut < 0 ? name : name.slice(0, cut)).trim());
      if (cut >= 0 && !subtitle.trim()) {
        setSubtitle(name.slice(cut + 2).trim());
      }
    }
  };

  const create = async (next: Mode | null) => {
    if (!title.trim() || !text.trim()) {
      setError("标题和文案都要填写");
      return;
    }
    setBusy(true);
    setError("");
    let episode: EpisodeSummary;
    try {
      episode = await request<EpisodeSummary>("/api/episodes", "POST", { title, subtitle, text, options });
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
      return;
    }
    if (next) {
      try {
        await request(`/api/episodes/${episode.id}/jobs`, "POST", { kind: next });
      } catch (e) {
        setFlash(`文案已保存，但没能开始${next === "make" ? "一键生成" : "AI 准备"}：${errorText(e)}`);
      }
    }
    onCreated();
    created.current = true;
    navigate(`/ep/${episode.id}`);
  };

  const seconds = speechSeconds(text, options.rate);
  const llmMissing = ready !== null && !ready.llm;
  const imageMissing = ready !== null && !ready.image;
  const making = mode === "make" && !imageMissing;
  const price = ready?.imagePrice ? `约 ${ready.imagePrice.toFixed(2)} 元` : "几毛钱";

  return (
    <Page>
      <PageHeader
        title="新建视频"
        subtitle="粘贴口播文案，选好配音。AI 负责纠正读音、设计画面、配音和出图，一张插画配上字幕，最后导出竖屏 MP4、纯音频和封面。"
      />
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.5fr)_minmax(340px,1fr)]">
        <Card className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <CardTitle className="mb-0">
              <FileText />
              文案
            </CardTitle>
            <Button size="sm" onClick={() => fileInput.current?.click()}>
              <FileUp />
              从文件导入
            </Button>
            <input
              ref={fileInput}
              type="file"
              accept=".md,.markdown,.txt,text/plain,text/markdown"
              hidden
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) {
                  importFile(file);
                }
                e.target.value = "";
              }}
            />
          </div>
          <div className="grid items-end gap-4 md:grid-cols-2">
            <Field label="标题" hint="显示在画面顶部和封面上" hintInline>
              <Input value={title} maxLength={60} placeholder="例如：负荆请罪" onChange={(e) => setTitle(e.target.value)} />
            </Field>
            <Field label="副标题" hint="可不填，显示在标题下面" hintInline>
              <Input value={subtitle} maxLength={60} onChange={(e) => setSubtitle(e.target.value)} />
            </Field>
          </div>
          <Field
            label="正文"
            hint="纯文字或 Markdown，格式符号不会读出来"
            hintInline
            aside={text.trim() ? `${speakableChars(text)} 字 · 配音约 ${formatElapsed(seconds)}` : null}
          >
            <Textarea
              className="min-h-86 text-reading"
              value={text}
              rows={16}
              placeholder={"战国时期，赵国有两位名臣……\n\n## 第一章：完璧归赵\n（用 ## 小标题或「第一章：……」分章节，导出后能拿到章节时间戳）"}
              onChange={(e) => setText(e.target.value)}
            />
          </Field>
          <Disclosure title="什么样的文案适合？" size="sm">
            <ul className="flex list-disc flex-col gap-1.5 pl-5 text-muted marker:text-ink">
              <li>
                <strong className="text-ink">适合</strong>：历史人文、讲故事、概念解读、诗词与传统文化等闭上眼睛也能听懂的讲解。整个视频只有一张
                AI 插画，图里没有文字，一集只有一个配音音色。长一点也没关系，20 分钟以内都很顺。
              </li>
              <li>
                <strong className="text-ink">不太适合</strong>
                ：教程、测评、带货（要看真实画面），财经数据（离不开图表），时事新闻和现代真实人物，多角色对话。
              </li>
              <li>
                「（停顿）」「【画面：……】」这类写给自己看的提示要先删掉，否则会被当成台词读出来。文案里的数字和容易读错的字，AI
                准备时会自动纠正读音。
              </li>
            </ul>
          </Disclosure>
        </Card>

        <div className="flex flex-col gap-5">
          <Card className="flex flex-col gap-4">
            <CardTitle className="mb-0">
              <AudioLines />
              配音
            </CardTitle>
            <VoicePicker
              voice={options.voice}
              rate={options.rate}
              compact
              onChange={(voice, rate) => setOptions({ ...options, voice, rate })}
            />
            <AmbienceFields ambience={options.ambience} onChange={(ambience) => setOptions({ ...options, ambience })} />
          </Card>

          <Card className="flex flex-col gap-4">
            <CardTitle className="mb-0">
              <Clapperboard />
              开始制作
            </CardTitle>
            <RadioGroup
              label="制作方式"
              value={making ? "make" : "prepare"}
              onChange={(v) => setMode(v as Mode)}
              className="grid gap-2.5"
            >
              <Radio value="make" disabled={imageMissing} className={modeTile}>
                <span className="flex flex-col gap-0.5">
                  <strong className="font-black">一键生成</strong>
                  <span className="text-label text-muted">
                    准备、配音、出图、导出一口气做完。出 1 张图{price}，20 分钟的视频导出约 2 分钟。
                  </span>
                </span>
              </Radio>
              <Radio value="prepare" className={modeTile}>
                <span className="flex flex-col gap-0.5">
                  <strong className="font-black">先 AI 准备</strong>
                  <span className="text-label text-muted">AI 纠正读音、设计画面并配好音，约 1 分钟。看过画面描述、听过配音再出图。</span>
                </span>
              </Radio>
            </RadioGroup>
            <Button variant="primary" block disabled={busy || llmMissing} onClick={() => create(making ? "make" : "prepare")}>
              {busy ? <Spinner /> : making ? <Zap /> : <Sparkles />}
              {making ? "保存并一键生成" : "保存并让 AI 准备"}
            </Button>
            <Button variant="link" className="self-center" disabled={busy} onClick={() => create(null)}>
              <Save />
              只保存文案，稍后再做
            </Button>
            {llmMissing || imageMissing ? (
              <Alert tone="warn">
                {llmMissing ? "还没有填写大模型设置，AI 没法准备读音和画面。" : `还不能出图，所以一键生成用不了：${ready?.imageError}`}{" "}
                <SettingsLink />
              </Alert>
            ) : null}
            {error ? <Alert tone="error">{error}</Alert> : null}
          </Card>
        </div>
      </div>
    </Page>
  );
};

// 制作方式的选项卡片：选中的那张填浅主色、带投影
const modeTile =
  "items-start gap-3 rounded-base border-2 border-ink bg-white p-3 transition-[background-color,box-shadow] duration-100 motion-reduce:transition-none " +
  "hover:bg-main-soft has-data-checked:bg-main-soft has-data-checked:shadow-brutal-sm has-data-disabled:opacity-55 has-data-disabled:hover:bg-white [&>button]:mt-0.5";
