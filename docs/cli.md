# 命令行制作视频

网页版（`npm run web`）能做的，命令行都能做，网页上的每个操作也都是在后台运行这些命令。下面这些只有命令行能做：对比不同生图平台或模型的效果、只导出一段或半分辨率的样片、硬件加速导出、在 Remotion 里逐帧预览，以及直接改 `storyboard.json` 里网页上没有入口的设置（停顿、背景音乐等）。

网页和命令行用的是同一套文件（`texts/`、`public/episodes/`、`out/`，在 `.env` 里设置了 `DATA_DIR` 时都在那个文件夹里，见 README 的「[数据目录](../README.md#数据目录)」），可以混着用。准备环境、填写 API Key 见 [README](../README.md#快速开始)，文案的写法见「[文案怎么写](../README.md#文案怎么写)」。命令行不会检查 uv 和 FFmpeg 装没装：运行一次 `npm run web` 按提示装好，或者按 README 里的命令自己装。

所有命令在项目文件夹里运行。**传给脚本的参数要写在 `--` 后面**，例如 `npm run images -- 001 --refs`，否则参数会被 npm 拿走。

## 一键生成

把文案放进项目根目录的 `texts/` 文件夹，文件名以集数编号开头，例如 `texts/002.《负荆请罪》.md`（`——` 前面是标题，后面是副标题，都显示在视频开头）。然后运行：

```powershell
npm run make -- 002
```

大模型写分镜 → 配音 → 出图 → 导出，成片在 `out/002.mp4`，封面在 `out/002-cover.jpg`。5 分钟左右的视频大约要 15–30 分钟，出图约 1–2 元。中途断了重新运行同一条命令即可，做完的部分不会重做、不会重复花钱。

## 分步制作

| 步骤 | 命令 | 说明 |
| --- | --- | --- |
| 1. 写分镜 | `npm run storyboard -- 002` | 写完自动生成配音、字幕和 `prompts.md` |
| 2. 检查、修改 | 看 `public/episodes/002/prompts.md`；改了 `storyboard.json` 就运行 `npm run voice -- 002` | 见「[修改视频内容](#修改视频内容)」 |
| 3. 出图 | `npm run images -- 002` | 第一次可以加 `--compare` 对比平台或模型 |
| 4. 预览 | `npm run dev` | 浏览器左侧选 `ep002`，按空格播放；`ep002-cover` 是封面 |
| 5. 导出 | `npm run render -- 002 --cover` | 成片在 `out/002.mp4`，封面在 `out/002-cover.jpg`；不加 `--cover` 只导出视频，单独生成封面用 `npm run cover -- 002` |

- 想先试看效果：写分镜时加 `--images 4`，生成一版 4 张图的看看画风和人物，满意了再用 `--force` 按正常张数重写分镜、重新出图。
- **没配置大模型**：可以让 AI 助手写分镜，或者运行 `npm run voice -- 002` 按配音时长生成草稿，再自己填写 `imageStyle`（画风）和各段画面的 `visual`、`prompt`。
- **不用生图 API**：把 `prompts.md` 里的提示词复制到[即梦](https://jimeng.jianying.com/)、[豆包](https://www.doubao.com/)等网页工具，出 16:9 横图（每条提示词已经写好三联画的构图），按分镜编号命名（`S01.jpg`……）放进 `public/episodes/002/images/`，再运行 `npm run voice -- 002`。
- 字幕已经烧在画面里；发布平台支持外挂字幕的话，也可以上传 `captions.srt`。

## 命令参考

网页版的启动参数（`npm run web`）见 [README](../README.md#2-启动网页)。

### npm run make：一键生成

依次执行：检查工具和 API Key → 写分镜（已有就跳过）→ 配音和时间线 → 给缺图的分镜出图（不询问费用，预计超过上限时在花钱前停止；被审核拦下的让大模型改写提示词重试一次）→ 导出 → 生成封面。仍然缺图的分镜暂时用相邻画面代替，结束时会列出编号。

| 参数 | 作用 | 默认 |
| --- | --- | --- |
| `--provider <平台>` | 生图平台，写法同 images | `.env` 的 `IMAGE_PROVIDER` |
| `--max-cost <元>` | 出图费用上限 | `20` |
| `--output <路径>` | 成片保存位置，封面存在同一个文件夹（`<文件名>-cover.jpg`） | `out/<集数>.mp4` |
| `--workers <数量>` | 出图时同时发出的请求数 | `2` |
| `--refs` | 出图带参考图，同 images | 不带参考图 |
| `--script`、`--voice`、`--rate`、`--images` | 同 storyboard，只在新写分镜时生效 | — |

已经有分镜时 make 直接沿用。分镜如果是草稿（没有提示词）或者没有画风，make 一开始就会停下，并提示怎么补。

### npm run storyboard：用大模型写分镜

| 参数 | 作用 | 默认 |
| --- | --- | --- |
| `--script <路径>` | 手动指定文案 | `texts/` 里以集数编号开头的 .md |
| `--force` | 已有分镜时重写。旧文件备份为 storyboard.bak.json；分镜编号会重排，旧图片可能对不上 | 已有分镜时拒绝覆盖 |
| `--style` | 只按内容重新推荐画风，改 `imageStyle`（旧文件同样备份） | — |
| `--voice <音色>` | 配音音色 | `zh-CN-YunxiNeural`（云希） |
| `--rate <语速>` | 如 `+10%`；放慢时写成 `--rate=-10%` | `+5%` |
| `--images <张数>` | 整集用这么多张图，每张从左到右画三段画面。开场和每章至少 1 张；想先试看效果，写 4 左右 | 约每 30 秒一张、每段约 10 秒 |

大模型依次做这几件事：

1. **纠正读音**：多音字、生僻字和古代人名、地名（如 `"单于": "蝉于"`），以及所有带阿拉伯数字的说法（如 `"公元前221年": "公元前二百二十一年"`、`"3-5年": "三到五年"`），写进 `pronunciation`，只影响配音。脚本会用拼音字典和数字换算核对，对不上的不采用。
2. **推荐画风**：按题材、时代和基调给整集定一个画风，写进 `imageStyle`。只写怎么画；三联画的构图要求（各段主体居中、统一地平线）和「不要边框和文字」在出图时自动加上。
3. **定角色表**：
   - 只挑戏份最重的主要人物固定外貌，写进 `cast`。人数按图片张数定，大约每 3 张图一个，最多 6 个（10 张图最多 3 个），没有主要人物时为空；顺带一提的人物在分镜里用文字描述。
   - 不同时代的同一称呼会拆成不同角色（如「东汉少年皇帝」「明熹宗」）。
4. **写分镜**：把句子按顺序分成一段段画面，各段时长尽量接近，相邻三段画在同一张图上——每段只画一个场景、主体居中，用角色名指代人物，同一章节沿用地点和光线；这张图里出现的角色记在图的 `cast` 里。

大模型也会出错，写完后看一遍 `prompts.md`、在预览里听一听，不对的地方直接改 storyboard.json。

### npm run voice：配音、字幕、时间线

改完 storyboard.json 或手动放了图片后运行。只合成改过的句子；台词和停顿都没改时直接沿用上次的配音，一秒左右完成。还没有分镜时，按配音时长生成一份草稿（没有提示词和画风）。

| 参数 | 作用 |
| --- | --- |
| `--redraft` | 按文案重新生成草稿，提示词会清空（旧文件备份为 storyboard.bak.json） |
| `--fill-missing` | 还没有图片的分镜暂时用相邻画面的图片，和 make 导出前一样（网页版导出时用） |
| `--script`、`--voice`、`--rate`、`--images` | 同 storyboard，只在生成新草稿时生效；已有分镜的音色、语速直接改 storyboard.json |

分镜写好后再改 .md 文案，脚本只提示两边哪里不一致，不会覆盖分镜。

### npm run images：调用 API 出图

| 参数 | 作用 | 默认 |
| --- | --- | --- |
| `--only <编号>` | 只画这些分镜，如 `S03,S07`，已有图片也重画 | — |
| `--force` | 已有图片的分镜也重画 | 跳过已有图片 |
| `--provider <平台>` | `bailian`（或 `qwen`、`aliyun`）、`ark`（或 `seedream`、`doubao`） | `.env` 的 `IMAGE_PROVIDER` |
| `--compare [模型]` | 从整集均匀挑 4 张，两个平台各出一份，或对比指定模型（如 `--compare z-image-turbo,qwen-image-3.0`）；存到 `compare/` 并生成对比页，不影响正式图片 | — |
| `--refs` | 带参考图：先给角色画定妆图，再作为参考图一起传给生图接口，人物前后更一致，费用会多一些 | 不带参考图，角色外貌写进提示词 |
| `--auto-fix` | 被内容审核拦下时让大模型改写提示词重试一次，改写后的提示词写回 storyboard.json | — |
| `--max-cost <元>` | 预计费用超过就停止 | 不限 |
| `--dry-run` | 只列出要画的图和完整提示词，不花钱 | — |
| `--yes`、`-y` | 跳过费用确认 | — |
| `--workers <数量>` | 同时发出的请求数，常被限流时改成 1 | `2` |
| `--keep-png` | 保留 PNG 原图 | 转成 JPEG |

出图前会显示张数和预计费用，输入 `y` 才开始。审核没通过或失败的不收费，结束时会列出编号，改好各段的 `prompt` 后用 `--only` 重画。

**人物前后一致**：同一张图里的三段由一次生成画出，人物自然一致。默认不带参考图，角色外貌用文字写进每条提示词。加 `--refs` 时，全集出现在 2 张及以上图里的角色会先各画一张定妆图（`images/cast/角色名.jpg`），之后每张图把出场角色的定妆图作为参考图一起传给生图接口；只出现在 1 张图里的角色不新画定妆图，外貌直接写进提示词。

- 支持参考图的模型：Seedream 4.0 及以上、qwen-image-3.0（每次最多 3 张）、qwen-image-2.x；`z-image-turbo` 不支持。
- 定妆图不满意：删掉 `images/cast/` 里对应的图，或者改 `cast` 里的外貌（改了外貌或画风会自动重画），再用 `--refs --only` 重画用到这个角色的分镜。也可以按角色名放一张自己准备的图，不会被覆盖。
- 想先看人物是否一致，用 `--refs --only` 挑几个同一角色的画面出图（写完分镜时会提示挑哪几个）。

### 其他命令

```powershell
npm run dev                                          # 预览：左侧选集数，按空格播放；改了文件刷新浏览器即可
npm run dev -- --port=3001                           # 默认端口被占用时换一个
npm run render -- 001                                # 导出到 out/001.mp4（写成 ep001 也可以）
npm run render -- 001 --cover                        # 导出视频，再用同一份打包生成封面 out/001-cover.jpg
npm run render -- 001 out/001-v2.mp4                 # 指定文件名
npm run render -- 001 --frames=0-899                 # 只导出前 30 秒，快速检查
npm run render -- 001 --scale=0.5                    # 半分辨率，适合发样片
npm run cover -- 001                                 # 生成封面 out/001-cover.jpg：第一张图 + 黑底白字标题（样式在 src/Cover.tsx）
npm run cover -- 001 --output out/001-cover.png      # 指定文件名，可以是 .jpg 或 .png
npm run still -- 001 out/frame.png --frame=60        # 导出第 2 秒的画面
uvx --from edge-tts edge-tts --list-voices | Select-String zh-CN   # 查看中文音色
npm run lint                                         # 改过 src/ 之后检查视频模板代码
```

render、still 的集数要写在最前面，后面的参数原样交给 Remotion（见 [remotion render](https://www.remotion.dev/docs/cli/render) 的参数说明）。导出视频默认加 `--crf=23`（Remotion 默认是画质更高的 18；画面是缓慢移动的插画，看不出差别，文件小一半以上）；自己写了 `--crf` 或 `--video-bitrate` 时以你写的为准。它们先单独打包视频模板，再只放进这一集用到的配音和图片（同一个磁盘上用硬链接，不占空间），用完就删，集数再多导出也不会变慢。不要直接运行 `npx remotion render`：它会把整个 public 文件夹（所有集的图片和配音）复制一份，设置了数据目录时还找不到素材。

## 修改视频内容

视频内容都由 `public/episodes/<集数>/storyboard.json` 决定，改完运行 `npm run voice -- <集数>` 生效。不熟悉 JSON 可以让 AI 助手来改；格式写错时，脚本会提示错在第几行。

每个画面（`S01`……）是一张图，`panels` 是这张图从左到右的 1–3 段，每段有自己的 `visual`、`prompt` 和 `lines`：

```json
{"id": "S01", "cast": ["大禹"], "panels": [
  {"visual": "洪水淹没村庄", "prompt": "……", "lines": ["……", "……"]},
  {"visual": "大禹登场", "prompt": "……", "lines": ["……"]},
  {"visual": "部落议事", "prompt": "……", "lines": ["……"]}
]}
```

台词、读音、音色语速、画风、角色外貌、画面说明、出图提示词、画面里的角色，在网页上就能改；下表里停顿、背景音乐、`negativePrompt`、章节卡这几项，网页上还没有入口，要直接改这个文件。

| 想要 | 改哪里 |
| --- | --- |
| 改台词 | 各段的 `lines` |
| 纠正读音 | `pronunciation`，如 `"单于": "蝉于"`、`"221年": "二百二十一年"`，字幕仍显示原文 |
| 换音色、语速 | `voice`、`rate`。常用音色：云希 `zh-CN-YunxiNeural`（默认）、云扬 `zh-CN-YunyangNeural`（新闻腔）、云健 `zh-CN-YunjianNeural`、晓晓 `zh-CN-XiaoxiaoNeural` |
| 句间停顿 | `pauses`（秒）：`line` 是同一段的两句之间，`scene` 是换段、换图时 |
| 某段停太久或太短 | 把 `lines` 挪到相邻的段；一张图最多 3 段，挪动后这张图要重画 |
| 背景音乐 | 音乐放进该集文件夹，设置 `"bgm": {"file": "bgm.mp3", "volume": 0.08}` |
| 画风 | `imageStyle`，拼在每条提示词开头，只写怎么画。是空的就没法出图：运行 `npm run storyboard -- 002 --style` 让大模型推荐，或者自己写 |
| 不希望出现的东西 | `negativePrompt`，只有千问生图的 3.0、2.0 系列会用；其他模型要写进 `imageStyle` |
| 画面说明、出图提示词 | 各段的 `visual`、`prompt` |
| 角色长相 | `cast`（角色表），`"角色名": "外貌设定"`，只写各个画面都不变的特征 |
| 画面里有哪些角色 | 图的 `cast`，如 `["东汉少年皇帝"]`，名字和角色表一致；`prompt` 里直接写角色名 |
| 章节卡 | 章节分镜（`"type": "chapter"`）：`lines` 改成 `[]` 就只显示不读，停留秒数用 `hold`（默认 1.8）；显示的文字改 `title`、`kicker` |

改了画风、平台后想把图全部重画：`npm run images -- 002 --force`（会重新收费）。

## 常见问题

**一键生成后有一张图和相邻的一样？** 那张图没生成出来（通常是审核没过），暂时用了相邻画面。改好它各段的 `prompt` 后运行 `npm run images -- 002 --only 编号`，再运行 `npm run render -- 002 --cover`。

**人物前后长得不一样？** 带参考图重画：`npm run images -- 002 --force --refs`（会重新收费）。只想换画风的话，用 `npm run storyboard -- 002 --style`。

**想少出几张图？** 新写分镜时加 `--images`，如 `npm run make -- 002 --images 8`。已有分镜的要先运行 `npm run storyboard -- 002 --force --images 8`，原来的图片对不上，要重画。

**换音色？** 新写分镜时加 `--voice`，已有分镜改 storyboard.json 的 `voice`。

**独立显卡能加快导出吗？** 基本不能：分镜、配音、出图都在云端，只有导出在本机，主要靠 CPU。有 NVIDIA 显卡（驱动 525 以上）时，`npm run render -- 002 --hardware-acceleration=if-possible --video-bitrate=10M` 最多快四分之一左右；没有 NVIDIA 显卡不要加，会导出失败。
