# 命令行制作视频

网页版（`npm run web`）能做的，命令行都能做，网页上的每个操作也都是在后台运行这些命令。下面这些只有命令行能做：在 Remotion 里逐帧预览背景和封面、只更新封面、直接改 `episode.json` 里网页上没有入口的设置（开头和结尾的停顿、氛围声的精确音量、负面提示词等）。

网页和命令行用的是同一套文件（`texts/`、`public/episodes/`、`out/`，在 `.env` 里设置了 `DATA_DIR` 时都在那个文件夹里，见 README 的「[数据目录](../README.md#数据目录)」），可以混着用。准备环境、填写 API Key 见 [README](../README.md#快速开始)，文案的写法见「[文案怎么写](../README.md#文案怎么写)」。命令行不会检查 uv 和 FFmpeg 装没装：运行一次 `npm run web` 按提示装好，或者按 README 里的命令自己装。

所有命令在项目文件夹里运行。**传给脚本的参数要写在 `--` 后面**，例如 `npm run image -- 001 --force`，否则参数会被 npm 拿走。

## 一键生成

把文案放进项目根目录的 `texts/` 文件夹，文件名以集数编号开头，例如 `texts/002.《负荆请罪》.md`（`——` 前面是标题，后面是副标题，显示在画面顶部和封面上）。然后运行：

```powershell
npm run make -- 002
```

AI 准备 → 配音 → 出图 → 导出，视频在 `out/002.mp4`，纯音频在 `out/002.m4a`，封面在 `out/002-cover.jpg`（9:16）、`out/002-cover-3x4.jpg`、`out/002-cover-1x1.jpg`。出图 1 张约 0.13 元；20 分钟的视频导出约 2 分钟。中途断了重新运行同一条命令即可，做完的部分不会重做、不会重复花钱。

## 分步制作

| 步骤 | 命令 | 说明 |
| --- | --- | --- |
| 1. AI 准备 | `npm run ai -- 002` | 纠正读音、设计画面，写进 `episode.json`，接着自动配音 |
| 2. 检查、修改 | 改了 `episode.json` 或文案就运行 `npm run voice -- 002` | 见「[修改视频内容](#修改视频内容)」 |
| 3. 出图 | `npm run image -- 002` | 存成 `public/episodes/002/image.jpg` |
| 4. 预览 | `npm run dev` | 浏览器左侧选 `ep002`，按空格播放；`ep002-backdrop` 是视频背景，`ep002-cover` 等是封面 |
| 5. 导出 | `npm run render -- 002` | 视频、纯音频和三张封面都在 `out/` |

- **没配置大模型**：运行 `npm run voice -- 002`，会按默认设置新建 `episode.json` 并配好音，再自己填写 `prompt`（画面描述）和 `imageStyle`（画风）。
- **不用生图 API**：运行 `npm run image -- 002 --dry-run` 看完整的提示词，复制到[即梦](https://jimeng.jianying.com/)、[豆包](https://www.doubao.com/)等网页工具，出 9:16 竖图，存成 `public/episodes/002/image.jpg`。
- 字幕在导出时烧进画面；发布平台支持外挂字幕的话，也可以上传 `public/episodes/002/captions.srt`。

## 命令参考

网页版的启动参数（`npm run web`）见 [README](../README.md#2-启动网页)。

### npm run make：一键生成

依次执行：检查工具和 API Key → AI 准备（已经有画面描述或画面时跳过）→ 配音、混音和时间线 → 出图（已有画面时跳过；被审核拦下时让大模型改写提示词重试一次）→ 导出视频、纯音频和封面。

| 参数 | 作用 | 默认 |
| --- | --- | --- |
| `--provider <平台>` | 生图平台，写法同 image | `.env` 的 `IMAGE_PROVIDER` |
| `--output <路径>` | 视频保存位置，纯音频和封面放在同一个文件夹，名字跟着变 | `out/<集数>.mp4` |
| `--script`、`--voice`、`--rate` | 同 ai，只在还没准备过时生效 | — |

### npm run ai：用大模型准备读音和画面

| 参数 | 作用 | 默认 |
| --- | --- | --- |
| `--script <路径>` | 手动指定文案 | `texts/` 里以集数编号开头的 .md |
| `--force` | 已经准备过时重新来一遍：读音和画面都重写，旧文件备份为 `episode.bak.json`，其他设置不变 | 已经准备过时拒绝覆盖 |
| `--cover` | 只重新设计画面（画风和画面描述），读音和其他设置不动 | — |
| `--voice <音色>` | 配音音色 | `zh-CN-XiaoxiaoNeural`（晓晓） |
| `--rate <语速>` | 如 `+5%`；放慢时写成 `--rate=-10%` | `+0%` |

大模型做两件事：

1. **纠正读音**：多音字、生僻字和古代人名、地名（如 `"单于": "蝉于"`），以及所有带阿拉伯数字的说法（如 `"公元前221年": "公元前二百二十一年"`、`"3-5年": "三到五年"`），写进 `pronunciation`，只影响配音。脚本会用拼音字典和数字换算核对，对不上的不采用。
2. **设计封面海报**：读完整篇文案，像设计电影海报一样提炼视觉中心，写出画风（`imageStyle`）、画面说明（`visual`）、画面描述（`prompt`），以及写进图里的海报标题（`posterTitle`，最多 8 个字，长标题会提炼成短的）和标题字体（`titleStyle`）。出图时自动加上海报构图（主体和标题在上半部，正中偏下留给字幕）。

大模型也会出错，写完后在预览里听一听、看一看，不对的地方直接改 `episode.json`。

### npm run voice：配音、混音、字幕、时间线

改了文案或 `episode.json` 后运行。台词直接读 `texts/` 里的文案，只合成改过的句子；只改了停顿或氛围声时只重新拼接、混音，几秒就好。还没有 `episode.json` 时按默认设置新建一个。

生成 `audio.m4a`（人声，打开氛围声时混在一起）、`timeline.json`、`captions.srt` 和 `captions.ass`（导出时烧进画面的字幕）。

| 参数 | 作用 |
| --- | --- |
| `--script <路径>` | 手动指定文案 |
| `--voice`、`--rate` | 只在新建 `episode.json` 时生效；已有的直接改 `episode.json` |

### npm run image：调用 API 出图

| 参数 | 作用 | 默认 |
| --- | --- | --- |
| `--force` | 已有画面也重画（会重新收费） | 已有画面时跳过 |
| `--provider <平台>` | `bailian`（或 `qwen`、`aliyun`）、`ark`（或 `seedream`、`doubao`） | `.env` 的 `IMAGE_PROVIDER` |
| `--dry-run` | 只显示完整的提示词，不花钱 | — |

出 1 张 1152×2048 的竖图。被内容审核拦下时，配置了大模型的话会让它改写提示词重试一次，改写后的提示词写回 `episode.json`。

### npm run render：导出

```powershell
npm run render -- 001                              # 导出 out/001.mp4、out/001.m4a 和三张封面
npm run render -- 001 --output D:\成片\001.mp4      # 指定视频保存位置，纯音频和封面放在同一个文件夹
```

先更新配音和时间线（没改动时几秒就好），再用 Remotion 渲染一张视频背景（画面 + 压暗 + 标题）和三张封面，最后用 FFmpeg 把背景、字幕和音频合成 MP4（H.264，CRF 23，24 fps），第一帧换成 9:16 封面，平台默认取第一帧当封面时就是它。画面是静止的，不逐帧渲染，编码速度约 15 倍速。

Remotion 只打包视频模板和这一集的画面（同一个磁盘上用硬链接，不占空间），用完就删。不要直接运行 `npx remotion`：设置了数据目录时它找不到素材。

### 其他命令

```powershell
npm run dev                                   # 预览：左侧选集数，按空格播放；改了文件刷新浏览器即可
npm run dev -- --port=3001                    # 默认端口被占用时换一个
npm run cover -- 001                          # 只更新三张封面（改了标题或画面、不想重新导出视频时）
npm run cover -- 001 --output out/新封面       # 指定保存位置和文件名开头
uvx --from edge-tts edge-tts --list-voices | Select-String zh-CN   # 查看中文音色
npm run lint                                  # 改过 src/ 或 web/src/ 之后检查代码
```

## 修改视频内容

台词就是 `texts/` 里的文案，其他都在 `public/episodes/<集数>/episode.json` 里，改完运行 `npm run voice -- <集数>` 生效（画面描述和画风要重画才生效）。不熟悉 JSON 可以让 AI 助手来改；格式写错时，脚本会提示错在第几行。

新建一集时用的默认值（音色、语速、停顿三档、氛围声）和所有集共用的设置（字幕字号和位置、封面尺寸、出图尺寸等）在 `config/defaults.json`，命令行和网页都读这个文件。改了默认值只影响之后新建的集；改字幕位置、封面尺寸这类共用设置，重新导出就生效（网页版要重新运行 `npm run web`）。

| 想要 | 改哪里 |
| --- | --- |
| 改台词 | `texts/` 里的文案 |
| 纠正读音 | `pronunciation`，如 `"单于": "蝉于"`、`"221年": "二百二十一年"`，字幕仍显示原文 |
| 换音色、语速 | `voice`、`rate`。常用音色：云希 `zh-CN-YunxiNeural`（默认）、云扬 `zh-CN-YunyangNeural`（新闻腔）、云健 `zh-CN-YunjianNeural`、晓晓 `zh-CN-XiaoxiaoNeural` |
| 停顿 | `pauses`（秒）：`start` 开头、`line` 同一段的两句之间、`paragraph` 段落之间、`chapter` 章节前后、`end` 讲完以后 |
| 氛围声 | `ambience`：默认 `null`（不加）；要加就写 `{"noise": "brown", "level": -18}`，`noise` 是 `brown`（棕噪）或 `pink`（粉噪），`level` 是比人声低多少 LU（-40 到 -6） |
| 画风 | `imageStyle`，拼在画面描述后面，末尾那段通用要求不要删 |
| 画面 | `prompt`（画什么）；`visual` 是给自己看的画面说明 |
| 海报标题 | `posterTitle`（写进图里的字，最多 8 个字）、`titleStyle`（字体样式）；`posterTitle` 空着就不在图里写字，视频和封面上由程序叠标题。生图模型偶尔会写错字，看一眼，不对就重画 |
| 不希望出现的东西 | `negativePrompt`，只有千问生图的 3.0、2.0 系列会用；其他模型要写进 `imageStyle` |

改了画面描述或画风后重画：`npm run image -- 002 --force`（会重新收费）。

## 常见问题

**导出报错说没有字幕组件（libass）？** 换成完整版 FFmpeg：Windows 用 `winget install Gyan.FFmpeg`，Mac 用 `brew install ffmpeg`。

**预览和成片的字幕不太一样？** 网页预览用浏览器画字幕，成片由 FFmpeg（libass）烧进画面，字号、位置一样，描边的柔和程度略有差别。

**长文案（10–20 分钟）要注意什么？** 不用特别处理：配音按句合成、按句缓存，改一句只重配一句；AI 设计画面时会读全文；导出 20 分钟的视频约 2 分钟，文件约 40–70 MB。分好章节的话，导出后在网页上能复制章节时间戳。
