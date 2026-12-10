# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2"]
# ///
"""口播文案 → 配音（可加氛围声）+ 字幕 + 时间线。

在项目根目录运行（001 是集数编号）：
    npm run voice -- 001
等价于：
    uv run scripts/build_episode.py 001

- 台词直接读 texts/ 里以 "001" 开头的 .md 文案，改了文案重新运行即可。
- 音色、语速、停顿、读音、氛围声和画面提示词在 public/episodes/001/episode.json 里；
  第一次运行时没有这个文件就按默认设置新建一个。
- 配音按句缓存在 .cache/tts，只有改动过的句子才会重新合成。
- 生成 audio.m4a（配音 + 氛围声）、captions.srt、captions.ass（导出时烧进画面）和 timeline.json。
- .env 里设置了 DATA_DIR 时，texts/、public/episodes/、out/ 都在那个文件夹里。
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import wave
from array import array
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import edge_tts
from envfile import read_env

ROOT = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """放文案、各集素材和成片的文件夹：.env 里的 DATA_DIR（系统环境变量里有值时优先），
    没设置就是项目文件夹。里面的结构和项目文件夹一样：texts/、public/episodes/、out/。"""
    value = (os.environ.get("DATA_DIR") or "").strip() or read_env(ROOT).get("DATA_DIR", "")
    if not value:
        return ROOT
    return Path(os.path.abspath(ROOT / os.path.expandvars(os.path.expanduser(value))))


DATA_DIR = data_dir()
SCRIPTS_DIR = DATA_DIR / "texts"
# timeline.json 里的图片、配音路径（episodes/<集数>/…）都相对这个文件夹，它也是 Remotion 预览时的 public 文件夹
ASSET_DIR = DATA_DIR / "public"
EPISODES_DIR = ASSET_DIR / "episodes"
OUT_DIR = DATA_DIR / "out"
CACHE_DIR = ROOT / ".cache" / "tts"
# 每集拼好的整条配音（只有人声，几十分钟的 wav 很大，所以不放在数据目录里）和它是按什么拼出来的
NARRATION_CACHE = ROOT / ".cache" / "narration"
REGISTRY = ROOT / "src" / "episodes.json"

EPISODE_FILE = "episode.json"
AUDIO_FILE = "audio.m4a"
IMAGE_STEM = "image"  # 画面图片：public/episodes/<集数>/image.jpg（也可以是 png、webp）
# 两边共用的默认值（成片尺寸、音色、停顿、氛围声、字幕、封面、出图尺寸等）都在 config/defaults.json，网页和视频模板也读它
CONFIG = json.loads((ROOT / "config" / "defaults.json").read_text(encoding="utf-8"))
SAMPLE_RATE = 24000
FPS = CONFIG["video"]["fps"]  # 画面是静止的，帧率只影响字幕淡入是否顺滑
CLIP_CACHE_VERSION = 1  # 改了 trim_silence 的裁剪规则就加一，让缓存里每句配音的时长重新计算
MIX_VERSION = 1  # 改了 mix_audio 的混音方式就加一，让 audio.m4a 重新生成
EPISODE_RE = re.compile(r"[A-Za-z0-9-]+")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
SIZE = (CONFIG["video"]["width"], CONFIG["video"]["height"])
ASPECT_HINT = "竖版9:16构图"
DEFAULT_VOICE = CONFIG["voice"]["default"]
DEFAULT_RATE = CONFIG["voice"]["rate"]
DEFAULT_PAUSES = dict(CONFIG["pauses"]["presets"][CONFIG["pauses"]["default"]])
MAX_PAUSE = 30.0
# 氛围声由 ffmpeg 现场生成，没有版权问题：brown 棕噪（低沉，像远处的瀑布）、pink 粉噪（柔和，像细雨）
NOISES = tuple(CONFIG["ambience"]["noises"])
DEFAULT_AMBIENCE = dict(CONFIG["ambience"]["defaultOn"])
AMBIENCE_LEVELS = tuple(float(v) for v in CONFIG["ambience"]["levelRange"])
TARGET_LUFS = -16.0  # 人声的响度目标，和常见短视频平台的音量差不多；双声道成片的响度和它一样
TRUE_PEAK = -3.0  # 给 AAC 编码的峰值过冲留余量，避免成片削波
FADE_OUT = 1.5  # 讲完以后画面和声音淡出的秒数（不超过结尾停顿，不会盖住人声）
# 追加在大模型推荐的画风后面的通用要求：整张图是一幅完整的海报，不要边框和拼贴（文字的要求按有没有海报标题另加，见 image_prompt）
STYLE_SUFFIX = "整幅画面完整连续，不要边框、不要分格、不要拼贴"
# 以前的画风末尾带着「不要任何文字」，现在海报标题要画进图里，出图时把这句去掉
LEGACY_NO_TEXT = "，画面中不要出现任何文字、字母、题款、印章或水印"
# 海报构图：主体和标题在上半部，正中偏下留给字幕（CAPTION_Y）
POSTER_LAYOUT = ("电影海报式的主视觉构图：一个醒目的视觉中心，前景、中景、远景层次分明，光影有戏剧性；"
                 "主体和标题集中在画面上半部，画面中部偏下到底部是色调统一、相对简洁的延伸背景")
MAX_POSTER_TITLE = CONFIG["poster"]["maxTitle"]  # 画进图里的海报标题最多几个字，太长容易写错
POSTER_SIZE = tuple(CONFIG["poster"]["imageSize"])
COVERS = CONFIG["covers"]  # 三张封面，文件名是 <集数>-<id>.jpg，Remotion 里是 ep<集数>-<id>
# 负面提示词：只有支持它的生图接口（如千问生图）会用到，也可以粘贴到网页工具的「不希望出现」一栏
DEFAULT_NEGATIVE = "水印，印章，签名，标志，边框，低画质，模糊，畸形的手，错别字"

CAPTION_MAX = 15  # 每条字幕最多显示的字数
# 字幕样式，网页预览的 src/components/Captions.tsx 也读这几个值
CAPTION_SIZE = CONFIG["caption"]["size"]
CAPTION_WIDTH = CONFIG["caption"]["maxWidth"]
CAPTION_Y = CONFIG["caption"]["y"]
# libass 的字号是字体的行高（思源黑体约 1.448 倍字身），换算成和 CSS 一样大的字
ASS_FONT_SCALE = 1.448
CAPTION_FONT = "Noto Sans SC"  # public/fonts/NotoSansSC-Bold.otf 的字体名

SECTION_WORDS = {"开场": "开场", "引言": "引言", "前言": "前言", "结尾": "结语", "结语": "结语", "总结": "总结", "尾声": "尾声"}
HEADING_RE = re.compile(r"^(第[一二三四五六七八九十百零〇两\d]+(?:阶段|部分|章|节|集|回|篇|幕))\s*[：:、.．\s]\s*(.+)$")
# 小标题开头的序号（一、 / （一） / 1、），只显示在章节卡上，不朗读
ORDINAL_RE = re.compile(r"^(?:[（(]\s*[一二三四五六七八九十百零〇两\d]+\s*[)）]|[一二三四五六七八九十百零〇两]+\s*[、.．]|\d+\s*[、.．)）])\s*")
FENCE_RE = re.compile(r"^(?:```|~~~)")
HR_RE = re.compile(r"^([-*_])(?:\s*\1){2,}$")  # 分隔线 --- *** ___
SETEXT_RE = re.compile(r"^=+$")
TABLE_SEP_RE = re.compile(r"^\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?$")
LINK_DEF_RE = re.compile(r"^\[[^\]]+\]:\s*\S")  # [id]: 网址、[^1]: 脚注
HASHTAG_LINE_RE = re.compile(r"^#[^\s#]+#?(?:\s*#[^\s#]+#?)+$|^#[^#]+#$")  # 整行都是话题标签
YAML_LINE_RE = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_-]*:(?:\s|$)|\s+\S|-\s)")
URL_RE = re.compile(r"https?://[^\s\u3000-\u303f\uff00-\uffef\u4e00-\u9fff]+")
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\u20E3]")
SENTENCE_RE = re.compile(r"[^。！？!?]+[。！？!?]*[”’」』）)]*")
BREAK_CHARS = set("，。！？；：、,.!?;:…—")
CLOSERS = set("”’」』）)》")
PUNCT = BREAK_CHARS | CLOSERS | set("“‘「『（(《·\"' 　")
TRAILING = "，。、；：,.;:—"


# ---------------------------------------------------------------- 文案解析


def clean_md_line(line: str) -> tuple[str, int]:
    """去掉一行文案里的 Markdown / HTML 格式符号、网址和 Emoji，返回 (文字, 标题级别)，不是标题时级别为 0。"""
    s = line.strip().lstrip("\ufeff")
    level = 0
    m = re.match(r"^(#{1,6})\s+", s)
    if m:
        level = len(m.group(1))
        s = re.sub(r"\s+#+\s*$", "", s[m.end():])
    else:
        s = re.sub(r"^(?:>\s*)+", "", s)
        s = re.sub(r"^(?:[-*+]|\d+[.)、])\s+", "", s)
        s = re.sub(r"^\[[ xX]\]\s+", "", s)
    if s.startswith("|") and s.endswith("|"):  # 表格行：各单元格用逗号连起来
        s = "，".join(c.strip() for c in s.strip("|").split("|") if c.strip())
    s = re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", s)
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)  # 图片
    s = re.sub(r"\[\^[^\]]*\]", "", s)  # 脚注
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)|\[([^\]]*)\]\[[^\]]*\]", lambda mm: mm.group(1) or mm.group(2) or "", s)  # 链接只留文字
    s = re.sub(r"</?[A-Za-z][^>]*>", "", s)  # HTML 标签、<网址>
    s = URL_RE.sub("", s)
    s = re.sub(r"[（(]\s*[)）]|【\s*】|\[\s*\]", "", s)  # 去掉网址后留下的空括号
    while True:  # 加粗、斜体、删除线、高亮：去掉符号，保留文字
        t = re.sub(r"(?<!\d)(\*{1,3}|~~|==)(?=\S)(.+?)(?<=\S)\1", r"\2", s)
        t = re.sub(r"(?<![A-Za-z0-9])(_{1,3})(?=\S)(.+?)(?<=\S)\1(?![A-Za-z0-9])", r"\2", t)
        if t == s:
            break
        s = t
    s = re.sub(r"(?<!\d)\*|\*(?!\d)", "", s)  # 落单的星号（3*4 这样的算式不动）
    s = re.sub(r"_{2,}|~~|==|`|#", "", s)
    s = EMOJI_RE.sub("", s)
    return re.sub(r"[ \t]{2,}", " ", s).strip(), level


def front_matter_end(lines: list[str]) -> int:
    """文件开头 --- 之间的 YAML 头信息（title: xxx 这类）不是文案，返回正文开始的行号。"""
    if not lines or lines[0].strip() != "---":
        return 0
    for i in range(1, min(len(lines), 60)):
        s = lines[i]
        if s.strip() in ("---", "..."):
            return i + 1 if i > 1 else 0
        if s.strip() and not YAML_LINE_RE.match(s):
            return 0
    return 0


def is_layout_line(s: str) -> bool:
    """只用来排版、没有台词的行：代码块围栏、分隔线、表格分隔行、链接定义、整行话题标签。"""
    return bool(FENCE_RE.match(s) or HR_RE.match(s) or SETEXT_RE.match(s) or LINK_DEF_RE.match(s)
                or HASHTAG_LINE_RE.match(s) or ("|" in s and TABLE_SEP_RE.match(s)))


def speakable(text: str) -> bool:
    # 只剩标点、符号的行没有可读的内容，还会让配音报错
    return any(ch.isalnum() for ch in text)


def parse_script(md_path: Path) -> list[dict]:
    """返回按顺序排列的单元：{"kind": "line"|"chapter", "text", "kicker", "title"}，text 是要朗读的文字。"""
    raw = md_path.read_text(encoding="utf-8-sig")
    raw = re.sub(r"<!--.*?-->", "", raw, flags=re.S)  # HTML 注释
    raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    lines = raw.splitlines()
    units: list[dict] = []
    in_fence = False
    for raw_line in lines[front_matter_end(lines):]:
        s = raw_line.strip()
        if FENCE_RE.match(s):
            in_fence = not in_fence
            continue
        if in_fence or not s or is_layout_line(s):
            continue
        text, level = clean_md_line(s)
        if not speakable(text):
            continue
        bare = ORDINAL_RE.sub("", text)
        m = HEADING_RE.match(text)
        section = SECTION_WORDS.get(bare.rstrip("：:。.！!"))
        if m:
            units.append({"kind": "chapter", "text": text, "kicker": m.group(1), "title": m.group(2).strip()})
        elif section:
            units.append({"kind": "chapter", "text": "", "kicker": "", "title": section})
        elif level:
            if level == 1 and not units:  # 文档最开头的一级标题视为整篇标题，不朗读
                continue
            units.append({"kind": "chapter", "text": bare if speakable(bare) else "", "kicker": "", "title": text})
        else:
            units.append({"kind": "line", "text": text})
    return units


def titles_from_filename(md_path: Path) -> tuple[str, str]:
    name = re.sub(r"^\d+[.\s_-]*", "", md_path.stem)
    title, _, subtitle = name.partition("——")
    return title.strip() or name, subtitle.strip()


def script_matches(filename: str, episode: str) -> bool:
    """判断文案文件名是否属于 episode，避免 01 误匹配到 010.xxx.md 或 001 误匹配到 001-2.md。"""
    stem = filename[:-3] if filename.lower().endswith(".md") else filename
    ep = episode.lower()
    low = stem.lower()
    if not low.startswith(ep):
        return False
    rest = low[len(ep):]
    if not rest:
        return True
    if rest[0].isascii() and rest[0].isalnum():
        return False
    if rest[0] == "-" and len(rest) > 1 and rest[1].isascii() and rest[1].isalnum():
        return False
    return True


def find_script(episode: str, explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.is_absolute() else (Path.cwd() / p)
    for folder in (SCRIPTS_DIR, ROOT):  # 根目录：兼容旧的存放位置
        found = sorted(p for p in folder.glob(f"{episode}*.md") if p.is_file() and script_matches(p.name, episode))
        if found:
            return found[0]
    return None


def missing_script(episode: str) -> str:
    return (f"没找到第 {episode} 集的文案：请把文案放进 {rel(SCRIPTS_DIR)}/ 文件夹，"
            f"文件名以 {episode} 开头（如 {episode}.标题.md），或用 --script 指定")


# ---------------------------------------------------------------- 配音（edge-tts，按句缓存）


def apply_pronunciation(text: str, pron: dict[str, str]) -> tuple[str, list[int]]:
    """按发音替换表生成朗读文本，同时返回「显示文字下标 → 朗读文字下标」的映射。"""
    if not pron:
        return text, list(range(len(text)))
    keys = sorted((k for k in pron if k), key=len, reverse=True)
    out: list[str] = []
    mapping: list[int] = []
    cur = 0
    i = 0
    while i < len(text):
        for k in keys:
            if text.startswith(k, i):
                v = pron[k]
                for j in range(len(k)):
                    mapping.append(cur + min(max(len(v) - 1, 0), j * len(v) // len(k)))
                out.append(v)
                cur += len(v)
                i += len(k)
                break
        else:
            mapping.append(cur)
            out.append(text[i])
            cur += 1
            i += 1
    return "".join(out), mapping


def cache_paths(tts_text: str, voice: str, rate: str) -> tuple[Path, Path]:
    key = hashlib.sha1(json.dumps([voice, rate, tts_text], ensure_ascii=False).encode("utf-8")).hexdigest()[:20]
    return CACHE_DIR / f"{key}.mp3", CACHE_DIR / f"{key}.json"


async def synth_one(tts_text: str, voice: str, rate: str, sem: asyncio.Semaphore, progress: list[int]) -> None:
    mp3, meta = cache_paths(tts_text, voice, rate)
    if mp3.exists() and meta.exists():
        return
    async with sem:
        last_err: Exception | None = None
        for attempt in range(4):
            try:
                comm = edge_tts.Communicate(tts_text, voice, rate=rate, boundary="WordBoundary")
                audio = bytearray()
                words = []
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        audio.extend(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        s = chunk["offset"] / 1e7
                        words.append([round(s, 4), round(s + chunk["duration"] / 1e7, 4), chunk["text"]])
                if not audio:
                    raise RuntimeError("没有收到音频数据")
                mp3.write_bytes(bytes(audio))
                meta.write_text(
                    json.dumps({"text": tts_text, "voice": voice, "rate": rate, "words": words}, ensure_ascii=False),
                    encoding="utf-8",
                )
                progress[0] += 1
                if progress[0] % 10 == 0 or progress[0] == progress[1]:
                    print(f"  已合成 {progress[0]}/{progress[1]}")
                return
            except Exception as err:  # 网络抖动时重试
                last_err = err
                await asyncio.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"配音失败：「{tts_text[:24]}」：{last_err}")


def synth_all(tts_texts: list[str], voice: str, rate: str) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    uniq = list(dict.fromkeys(tts_texts))
    todo = [t for t in uniq if not all(p.exists() for p in cache_paths(t, voice, rate))]
    print(f"配音（{voice}，语速 {rate}）：共 {len(uniq)} 句，需新合成 {len(todo)} 句，其余用缓存")
    if not todo:
        return

    async def run() -> None:
        sem = asyncio.Semaphore(4)
        progress = [0, len(todo)]
        await asyncio.gather(*(synth_one(t, voice, rate, sem, progress) for t in todo))

    asyncio.run(run())


def trim_silence(pcm: bytes, words: list) -> tuple[bytes, list]:
    """裁掉每句首尾的静音（edge-tts 每句自带约 0.1 秒前导、0.5 秒尾部静音），句间停顿统一由 pauses 控制。"""
    samples = array("h")
    samples.frombytes(pcm)
    if sys.byteorder == "big":
        samples.byteswap()
    n = len(samples)
    win = SAMPLE_RATE // 100
    threshold = 300  # 约 -40 dBFS

    def loud(i: int) -> bool:
        return max(map(abs, samples[i:i + win]), default=0) > threshold

    a = 0
    while a < n and not loud(a):
        a += win
    b = n
    while b > a and not loud(max(b - win, 0)):
        b -= win
    if a >= b:
        return pcm, words
    a = max(0, a - int(0.04 * SAMPLE_RATE))
    b = min(n, b + int(0.12 * SAMPLE_RATE))
    lead = a / SAMPLE_RATE
    shifted = [[max(0.0, s - lead), max(0.0, e - lead), w] for s, e, w in words]
    return pcm[a * 2:b * 2], shifted


def load_tts(tts_text: str, voice: str, rate: str) -> tuple[bytes, list]:
    mp3, meta = cache_paths(tts_text, voice, rate)
    pcm = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(mp3), "-f", "s16le", "-acodec", "pcm_s16le",
         "-ac", "1", "-ar", str(SAMPLE_RATE), "-"],
        capture_output=True, check=True,
    ).stdout
    words = json.loads(meta.read_text(encoding="utf-8"))["words"]
    return trim_silence(pcm, words)


def clip_info(tts_text: str, voice: str, rate: str) -> tuple[int, list]:
    """一句配音裁掉首尾静音后的采样数和逐词时间。第一次要解码 mp3，结果记进配音缓存的 json，以后直接读。"""
    _, meta = cache_paths(tts_text, voice, rate)
    data = json.loads(meta.read_text(encoding="utf-8"))
    trimmed = data.get("trimmed")
    if not trimmed or trimmed.get("version") != CLIP_CACHE_VERSION:
        pcm, words = load_tts(tts_text, voice, rate)
        trimmed = data["trimmed"] = {"version": CLIP_CACHE_VERSION, "samples": len(pcm) // 2, "words": words}
        tmp = meta.with_name(f"{meta.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(meta)
    return trimmed["samples"], trimmed["words"]


def clip_infos(tts_texts: list[str], voice: str, rate: str) -> dict[str, tuple[int, list]]:
    """批量取 clip_info，还没解码过的几句并行解码。"""
    uniq = list(dict.fromkeys(tts_texts))
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(uniq, pool.map(lambda t: clip_info(t, voice, rate), uniq)))


def replace_file(src: Path, dest: Path, retries: int = 8) -> None:
    """原子替换目标文件；Windows 上遇到预览或杀毒短暂占用时退避重试。"""
    for attempt in range(retries):
        try:
            src.replace(dest)
            return
        except PermissionError:
            if attempt == retries - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


def write_narration(path: Path, plan: list, voice: str, rate: str) -> None:
    """按拼接步骤写出整条配音：先写临时文件再原子替换，避免中途失败留下损坏文件。"""
    texts = list(dict.fromkeys(step for step in plan if isinstance(step, str)))
    with ThreadPoolExecutor(max_workers=8) as pool:
        audio = dict(zip(texts, pool.map(lambda t: load_tts(t, voice, rate)[0], texts)))
    tmp = path.with_name(f".{path.stem}.{os.getpid()}.tmp.wav")
    try:
        with wave.open(str(tmp), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SAMPLE_RATE)
            for step in plan:
                w.writeframes(b"\x00\x00" * step if isinstance(step, int) else audio[step])
        replace_file(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def narration_current(path: Path, stamp: Path, key: str) -> bool:
    """narration.wav 是不是按同样的台词和停顿拼出来的，而且之后没被改动过。"""
    try:
        data = json.loads(stamp.read_text(encoding="utf-8"))
        st = path.stat()
    except (OSError, ValueError):
        return False
    return data.get("key") == key and data.get("size") == st.st_size and data.get("mtime") == st.st_mtime_ns


def measure_loudness(path: Path) -> dict | None:
    probe = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af",
         f"loudnorm=I={TARGET_LUFS}:TP={TRUE_PEAK}:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", probe.stderr)
    try:
        stats = json.loads(m.group(0)) if m and probe.returncode == 0 else None
        return stats if stats and math.isfinite(float(stats["input_i"])) else None
    except (ValueError, KeyError):
        return None


def normalize_loudness(path: Path) -> tuple[float, float] | None:
    """两遍 loudnorm：先测量整条配音的响度，再统一到 TARGET_LUFS 附近。返回 (原始响度, 处理后响度)。"""
    stats = measure_loudness(path)
    if stats is None:
        print("注意：配音响度测量失败，本次跳过响度统一")
        return None
    tmp = path.with_name(path.stem + ".norm.wav")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(path), "-af",
         f"loudnorm=I={TARGET_LUFS}:TP={TRUE_PEAK}:LRA=11:measured_I={stats['input_i']}"
         f":measured_TP={stats['input_tp']}:measured_LRA={stats['input_lra']}"
         f":measured_thresh={stats['input_thresh']}:offset={stats['target_offset']}:linear=true",
         "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(tmp)],
        check=True,
    )
    replace_file(tmp, path)
    after = measure_loudness(path)
    return float(stats["input_i"]), float(after["input_i"]) if after else TARGET_LUFS


# ---------------------------------------------------------------- 字幕切分


def visible_len(s: str) -> float:
    return sum(0 if (ch in PUNCT or ch.isspace()) else (0.5 if ord(ch) < 128 else 1) for ch in s)


def char_times(display: str, tts_text: str, mapping: list[int], words: list) -> tuple[list, list]:
    """把逐词时间戳落到显示文字的每个字上；返回 (每字时间, 每字所属词序号)。
    局部窗口未命中时对多字词放宽搜索窗口以重新同步，避免跳过数字/符号后整句后续时间戳全部失配。"""
    t_times: list = [None] * len(tts_text)
    t_word: list = [None] * len(tts_text)
    pos = 0
    for wi, (s, e, w) in enumerate(words):
        w = w.strip()
        if not w:
            continue
        idx = tts_text.find(w, pos, pos + len(w) + 8)
        if idx < 0 and len(w) >= 2:
            idx = tts_text.find(w, pos, pos + len(w) + 48)
        if idx < 0:
            continue
        n = len(w)
        for k in range(n):
            t_times[idx + k] = (s + (e - s) * k / n, s + (e - s) * (k + 1) / n)
            t_word[idx + k] = wi
        pos = idx + n
    d_times = [t_times[m] if m < len(t_times) else None for m in mapping]
    d_word = [t_word[m] if m < len(t_word) else None for m in mapping]
    return d_times, d_word


def clause_spans(text: str) -> list[tuple[int, int]]:
    spans, start, i, n = [], 0, 0, len(text)
    while i < n:
        if text[i] in BREAK_CHARS:
            j = i
            while j < n and (text[j] in BREAK_CHARS or text[j] in CLOSERS):
                j += 1
            spans.append((start, j))
            start = i = j
        else:
            i += 1
    if start < n:
        spans.append((start, n))
    return [(a, b) for a, b in spans if visible_len(text[a:b]) > 0]


def merge_short(text: str, spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, b in spans:
        if out:
            pa, pb = out[-1]
            prev_len, cur_len = visible_len(text[pa:pb]), visible_len(text[a:b])
            ends_sentence = text[pa:pb].rstrip()[-1:] in "。！？!?"
            if (prev_len <= 4 or cur_len <= 3) and prev_len + cur_len <= CAPTION_MAX and not ends_sentence:
                out[-1] = (pa, b)
                continue
        out.append((a, b))
    return out


def split_long(text: str, spans: list[tuple[int, int]], word_starts: set[int]) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    for a, b in spans:
        total = visible_len(text[a:b])
        if total <= CAPTION_MAX:
            result.append((a, b))
            continue
        target = total / math.ceil(total / CAPTION_MAX)
        start = a
        while visible_len(text[start:b]) > CAPTION_MAX:
            best = None
            for c in sorted(x for x in word_starts if start < x < b):
                length = visible_len(text[start:c])
                if length > CAPTION_MAX:
                    break
                if best is None or abs(length - target) < abs(visible_len(text[start:best]) - target):
                    best = c
            if best is None:  # 没有词边界可用时按字数硬切
                best = start + 1
                while best < b and visible_len(text[start:best]) < target:
                    best += 1
            result.append((start, best))
            start = best
        result.append((start, b))
    return result


def line_captions(display: str, tts_text: str, mapping: list[int], words: list, t0: float, t1: float) -> list[dict]:
    d_times, d_word = char_times(display, tts_text, mapping, words)
    word_starts = {i for i in range(1, len(display)) if d_word[i] is not None and d_word[i] != d_word[i - 1]}
    spans = split_long(display, merge_short(display, clause_spans(display)), word_starts)
    caps: list[dict] = []
    for a, b in spans:
        ts = [d_times[i] for i in range(a, b) if d_times[i] is not None]
        text = display[a:b].strip().rstrip(TRAILING).strip()
        if not text:
            continue
        caps.append({"text": text, "start": t0 + ts[0][0] if ts else None, "end": t0 + ts[-1][1] if ts else None})
    # 补齐没有对上时间戳的连续片段：按字数比例在相邻有效时间之间均分，避免重叠或 0 秒闪断
    i = 0
    while i < len(caps):
        if caps[i]["start"] is not None:
            i += 1
            continue
        j = i
        while j + 1 < len(caps) and caps[j + 1]["start"] is None:
            j += 1
        lo = caps[i - 1]["end"] if i > 0 and caps[i - 1]["end"] is not None else t0
        hi = caps[j + 1]["start"] if j + 1 < len(caps) and caps[j + 1]["start"] is not None else t1
        if hi <= lo:
            hi = lo + 0.25 * (j - i + 1)
        weights = [max(1.0, visible_len(caps[k]["text"])) for k in range(i, j + 1)]
        total_w = sum(weights)
        cur = lo
        for k, w in zip(range(i, j + 1), weights):
            nxt_t = cur + (hi - lo) * (w / total_w)
            caps[k]["start"], caps[k]["end"] = cur, nxt_t
            cur = nxt_t
        i = j + 1
    for i in range(len(caps) - 1):  # 同一句内的字幕首尾相接，避免闪烁或倒挂
        caps[i]["end"] = max(caps[i]["start"], caps[i + 1]["start"])
    if caps:
        caps[-1]["end"] = max(caps[-1]["start"] + 0.1, min(t1, caps[-1]["end"] + 0.25))
    return caps


def finalize_captions(caps: list[dict]) -> list[dict]:
    caps.sort(key=lambda c: c["start"])
    for i, c in enumerate(caps):
        if i + 1 < len(caps):
            nxt = caps[i + 1]["start"]
            gap = nxt - c["end"]
            # 句间停顿很短时让上一条字幕停留到下一条出现，避免字幕闪断；绝不越过下一条起点造成重叠
            c["end"] = nxt if gap < 0.6 else min(c["end"], nxt)
            c["end"] = min(nxt, max(c["end"], c["start"] + 0.2))
            if c["end"] < c["start"]:
                c["end"] = c["start"]
        else:
            c["end"] = max(c["end"], c["start"] + 0.2)
        c["start"], c["end"] = round(c["start"], 3), round(c["end"], 3)
    return caps


# ---------------------------------------------------------------- 拆句


OPEN_QUOTES = {"“": "”", "「": "」", "『": "』", "（": "）"}
CLOSE_QUOTES = set(OPEN_QUOTES.values())


def split_sentences(text: str) -> list[str]:
    """按句末标点拆分长段，优先不在中文引号/括号内部拆断，避免出现孤立的半边引号。"""
    parts: list[str] = []
    start = 0
    depth = 0
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in OPEN_QUOTES:
            depth += 1
        elif ch in CLOSE_QUOTES and depth > 0:
            depth -= 1
            # 引号内以句末标点收尾（如「……。”」），闭合后若回到引号外就是一个完整句子断点
            if depth == 0 and i > start and text[i - 1] in "。！？!?":
                j = i + 1
                while j < n and text[j] in CLOSERS:
                    j += 1
                seg = text[start:j].strip()
                if seg:
                    parts.append(seg)
                start = i = j
                continue
        elif ch in "。！？!?" and depth == 0:
            j = i + 1
            while j < n and (text[j] in "。！？!?" or text[j] in CLOSERS):
                j += 1
            seg = text[start:j].strip()
            if seg:
                parts.append(seg)
            start = i = j
            continue
        i += 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    # 若引号未闭合或单段引语特别长（>120 字），再按常规句号拆分
    out: list[str] = []
    for p in parts:
        if len(p) > 120:
            sub = [s.strip() for s in SENTENCE_RE.findall(p) if s.strip()]
            out.extend(sub or [p])
        else:
            out.append(p)
    return out or [text]


def script_pieces(md_path: Path) -> list[tuple[dict, list[str]]]:
    """文案单元 + 每个单元要朗读的句子（过长的段落按句拆开，句间停顿和字幕都按句来）。"""
    units = parse_script(md_path)
    if not any(u["kind"] == "line" for u in units):
        die(f"{md_path.name} 里没有读到正文")
    pieces: list[tuple[dict, list[str]]] = []
    for u in units:
        if u["kind"] == "line" and len(u["text"]) > 45:
            pieces.append((u, split_sentences(u["text"])))
        else:
            pieces.append((u, [u["text"]] if u["text"] else []))
    return pieces


# ---------------------------------------------------------------- 构建


def die(msg: str) -> None:
    sys.stdout.flush()
    print(f"错误：{msg}", file=sys.stderr)
    sys.exit(1)


def fix_stdio() -> None:
    """Windows 控制台编码容错：遇到无法显示的字符用替代符而不是直接崩溃。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def check_episode_id(episode: str) -> str:
    if not EPISODE_RE.fullmatch(episode):
        die("集数编号只能包含字母、数字和 -（例如 001）")
    return episode


def rel(p: Path) -> str:
    try:
        return str(p.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(p)


def write_json(path: Path, data) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def write_text(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        replace_file(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_if_changed(path: Path, text: str) -> None:
    """内容没变就不写：网页靠修改时间判断成片是不是最新的，开着的预览也不会无故刷新。"""
    try:
        if path.read_text(encoding="utf-8") == text:
            return
    except OSError:
        pass
    write_text(path, text)


def read_registry() -> list[dict]:
    try:
        reg = json.loads(REGISTRY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in reg if isinstance(e, dict) and isinstance(e.get("id"), str)] if isinstance(reg, list) else []


def write_registry(reg: list[dict]) -> None:
    reg = sorted(reg, key=lambda e: e["id"])
    if reg == read_registry():
        return  # 没变就不写，免得开着的预览无故刷新
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY.with_name(".episodes.json.tmp")
    write_json(tmp, reg)
    tmp.replace(REGISTRY)


def register(episode: str, title: str) -> None:
    """把这一集登记到 src/episodes.json，Remotion 里才有 ep<集数>（预览）、背景和封面。"""
    write_registry([e for e in read_registry() if e["id"] != episode] + [{"id": episode, "title": title}])


def sync_registry() -> None:
    """按数据目录里各集的 timeline.json 重新登记：换了数据目录后，预览里列出的就是这个目录里的集。
    以前长卷版本留下的旧时间线（version 1）不登记。"""
    reg = []
    if EPISODES_DIR.is_dir():
        for d in EPISODES_DIR.iterdir():
            timeline = d / "timeline.json"
            if not EPISODE_RE.fullmatch(d.name) or not timeline.is_file():
                continue
            data = read_json(timeline)
            if data.get("version") == 2:
                reg.append({"id": d.name, "title": str(data.get("title") or "")})
    write_registry(reg)


def read_json(path: Path) -> dict:
    """读辅助文件：没有或者读不出来时当作空的。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_episode(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as err:
        die(
            f"{rel(path)} 格式有误（第 {err.lineno} 行第 {err.colno} 列）：{err.msg}\n"
            "  常见原因：漏了或多了逗号、引号没配对、用了中文引号包裹字段名。也可以让 AI 帮你修好这个文件。"
        )
    if not isinstance(data, dict):
        die(f"{rel(path)} 的内容应该是一个对象（{{...}}）")
    return data


def new_episode(voice: str | None = None, rate: str | None = None) -> dict:
    """一集的默认设置：画面提示词留空，由 npm run ai 让大模型来写，也可以自己填。"""
    return {
        "version": 2,
        "voice": voice or DEFAULT_VOICE,
        "rate": rate or DEFAULT_RATE,
        "pauses": dict(DEFAULT_PAUSES),
        "pronunciation": {},
        "ambience": None,
        "imageStyle": "",
        "visual": "",
        "prompt": "",
        "posterTitle": "",
        "titleStyle": "",
        "negativePrompt": DEFAULT_NEGATIVE,
    }


def number(v) -> bool:
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)


def episode_problem(data) -> str | None:
    """episode.json 的格式问题，没问题返回 None。"""
    if not isinstance(data, dict):
        return "episode.json 的内容应该是一个对象（{...}）"
    for key in ("voice", "rate", "imageStyle", "visual", "prompt", "posterTitle", "titleStyle", "negativePrompt"):
        if key in data and not isinstance(data[key], str):
            return f"episode.json 的 {key} 必须是文字"
    if len(poster_title(data)) > MAX_POSTER_TITLE:
        return f"posterTitle（画进图里的海报标题）最多 {MAX_POSTER_TITLE} 个字，太长容易写错"
    if re.search(r"[\"“”「」]", poster_title(data)):
        return "posterTitle 里不要有引号"
    pauses = data.get("pauses")
    if pauses is not None:
        if not isinstance(pauses, dict):
            return "episode.json 的 pauses 必须是对象"
        for k, v in pauses.items():
            if k not in DEFAULT_PAUSES:
                return f"pauses 里不认识 {k!r}，可以有：{'、'.join(DEFAULT_PAUSES)}"
            if not number(v) or not 0 <= v <= MAX_PAUSE:
                return f"pauses.{k} 必须是 0 到 {MAX_PAUSE:g} 之间的秒数（实际为 {v!r}）"
    pron = data.get("pronunciation")
    if pron is not None and (not isinstance(pron, dict) or not all(
            isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip() for k, v in pron.items())):
        return 'episode.json 的 pronunciation 格式应为 {"原文": "念法", ...}，键值都不能为空'
    amb = data.get("ambience")
    if amb is not None:
        if not isinstance(amb, dict) or amb.get("noise") not in NOISES:
            return f'ambience 应为 null（不要氛围声）或 {{"noise": "brown", "level": -18}}，noise 可选 {"、".join(NOISES)}'
        level = amb.get("level", DEFAULT_AMBIENCE["level"])
        if not number(level) or not AMBIENCE_LEVELS[0] <= level <= AMBIENCE_LEVELS[1]:
            return f"ambience.level 必须在 {AMBIENCE_LEVELS[0]:g} 到 {AMBIENCE_LEVELS[1]:g} 之间（比人声低多少 LU）"
    return None


def validate(data: dict) -> None:
    """检查 episode.json 的格式，有问题直接退出并说明。"""
    problem = episode_problem(data)
    if problem:
        die(problem)


def find_image(episode: str) -> str | None:
    """这一集的画面图片，返回相对 public/ 的路径。"""
    folder = EPISODES_DIR / episode
    for ext in IMAGE_EXTS:
        for name in (IMAGE_STEM + ext, IMAGE_STEM + ext.upper()):
            if (folder / name).is_file():
                return f"episodes/{episode}/{name}"
    return None


def poster_title(data: dict) -> str:
    return "".join(str(data.get("posterTitle") or "").split())


def image_prompt(data: dict) -> str:
    """完整的出图提示词：画面描述 + 海报构图 + 标题文字 + 统一画风 + 画面比例。
    有海报标题（posterTitle）时把它写进画面，标题放在引号里，生图模型写字更准。"""
    def clean(s) -> str:
        return str(s or "").replace(LEGACY_NO_TEXT, "").strip().rstrip("，。,.；; ")

    title = poster_title(data)
    if title:
        style = clean(data.get("titleStyle")) or "醒目的艺术字"
        text = (f"画面上方用{style}写着海报标题“{title}”，字形端正清晰、笔画准确，和画面融为一体；"
                "除了这几个字，画面中不要出现任何其他文字、字母、印章或水印")
    else:
        text = "画面中不要出现任何文字、字母、题款、印章或水印"
    parts = [clean(data.get("prompt")), POSTER_LAYOUT, text, clean(data.get("imageStyle")), ASPECT_HINT]
    return "，".join(p for p in parts if p)


def negative_prompt(data: dict) -> str:
    """负面提示词：没有海报标题时加上「文字」，有标题时不能排除文字。"""
    negative = str(data.get("negativePrompt") or DEFAULT_NEGATIVE)
    if not poster_title(data) and "文字" not in negative:
        negative = f"文字，字母，{negative}"
    return negative


def image_meta_path(episode: str) -> Path:
    """记下画面是按什么画的（主要是有没有把标题画进去）：自己换了图片以后就作废。"""
    return EPISODES_DIR / episode / "image.json"


def write_image_meta(episode: str, image: Path, title: str) -> None:
    st = image.stat()
    write_json(image_meta_path(episode), {"file": image.name, "size": st.st_size, "mtime": st.st_mtime_ns,
                                          "posterTitle": title})


def image_title(episode: str, image: str | None) -> str:
    """画面图片里画着的标题；不是程序画的图（或者后来换过）就当没有，视频和封面上由程序叠标题。"""
    if not image:
        return ""
    meta = read_json(image_meta_path(episode))
    try:
        st = (ASSET_DIR / image).stat()
    except OSError:
        return ""
    if meta.get("file") != Path(image).name or meta.get("size") != st.st_size or meta.get("mtime") != st.st_mtime_ns:
        return ""
    return str(meta.get("posterTitle") or "")


def chapter_label(unit: dict) -> str:
    return f"{unit['kicker']}：{unit['title']}" if unit["kicker"] else unit["title"]


def header_size(path: Path) -> tuple[int, int] | None:
    """从文件头读图片宽高，支持 PNG、JPEG、WebP；读不出来返回 None。"""
    with open(path, "rb") as f:
        head = f.read(30)
        if head.startswith(b"\x89PNG\r\n\x1a\n") and head[12:16] == b"IHDR":
            return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP" and len(head) == 30:
            kind = head[12:16]
            if kind == b"VP8X":
                return int.from_bytes(head[24:27], "little") + 1, int.from_bytes(head[27:30], "little") + 1
            if kind == b"VP8 ":
                return int.from_bytes(head[26:28], "little") & 0x3FFF, int.from_bytes(head[28:30], "little") & 0x3FFF
            if kind == b"VP8L":
                bits = int.from_bytes(head[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            return None
        if not head.startswith(b"\xff\xd8"):
            return None
        f.seek(2)
        while True:  # 逐个跳过 JPEG 的段，直到 SOF 段（里面记着宽高）
            marker = f.read(2)
            if len(marker) < 2 or marker[0] != 0xFF:
                return None
            code = marker[1]
            if code in (0xD9, 0xDA):  # 到了图像结尾或压缩数据，还没见到 SOF
                return None
            if code == 0xFF or code == 0x01 or 0xD0 <= code <= 0xD8:  # 填充字节和没有长度的标记
                if code == 0xFF:
                    f.seek(-1, 1)
                continue
            length = int.from_bytes(f.read(2), "big")
            if 0xC0 <= code <= 0xCF and code not in (0xC4, 0xC8, 0xCC):
                sof = f.read(5)
                return (int.from_bytes(sof[3:5], "big"), int.from_bytes(sof[1:3], "big")) if len(sof) == 5 else None
            if length < 2:
                return None
            f.seek(length - 2, 1)


def probe_size(path: Path) -> tuple[int, int] | None:
    try:
        size = header_size(path)
        if size and min(size) > 0:
            return size
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
             "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        w, h = (int(x) for x in out.split(",")[:2])
        return w, h
    except Exception:
        return None


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def ass_time(t: float) -> str:
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def caption_size(text: str) -> float:
    """一条字幕的字号（CSS 像素）：字多时缩小，保证始终一行。和 src/components/Captions.tsx 的算法一样。"""
    width = sum(0.55 if ord(ch) < 128 else 1 for ch in text)
    return min(CAPTION_SIZE, SIZE[0] * CAPTION_WIDTH / max(width, 1))


def ass_text(captions: list[dict]) -> str:
    """导出时烧进画面的字幕（ASS 格式，交给 ffmpeg 的 libass 渲染）：暖白色、柔和的深色描边，淡入出现。"""
    w, h = SIZE
    base = round(CAPTION_SIZE * ASS_FONT_SCALE)
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 2",
        "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        # 颜色是 &H透明度蓝绿红：字 #F7F0E6、约 92% 不透明；描边黑色、75% 不透明。位置在每条字幕里用 \an5\pos 定在 CAPTION_Y
        f"Style: Default,{CAPTION_FONT},{base},&H14E6F0F7,&H000000FF,&H40000000,&H00000000,-1,0,0,0,100,100,1,0,1,3,0,5,"
        "40,40,0,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    pos = rf"\an5\pos({w // 2},{round(h * CAPTION_Y)})"
    for c in captions:
        text = c["text"].replace("\\", "＼").replace("{", "｛").replace("}", "｝").replace("\n", " ")
        size = round(caption_size(c["text"]) * ASS_FONT_SCALE)
        tags = "{" + pos + r"\fad(150,0)\blur2" + (rf"\fs{size}" if size < base else "") + "}"
        lines.append(f"Dialogue: 0,{ass_time(c['start'])},{ass_time(c['end'])},Default,,0,0,0,,{tags}{text}")
    return "\n".join(lines) + "\n"


def noise_gain(noise: str, level: float) -> float:
    """氛围声要调多少 dB，才能比 TARGET_LUFS 的人声低 level LU。噪声是平稳的，量 20 秒就够了。"""
    probe = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-f", "lavfi", "-i",
         f"anoisesrc=color={noise}:sample_rate={SAMPLE_RATE}:amplitude=0.5:seed=7:duration=20",
         "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", probe.stderr)
    if probe.returncode != 0 or not found:
        die(f"没能生成氛围声（ffmpeg 不支持 anoisesrc？）：{probe.stderr.strip()[-300:]}")
    return TARGET_LUFS + level - float(found[-1])


def mix_audio(narration: Path, dest: Path, ambience: dict | None, total: float, fade: float) -> None:
    """人声 + 氛围声 → 双声道 AAC；氛围声开头 3 秒淡入，结尾 fade 秒和人声一起淡出。"""
    fade_out = f",afade=t=out:st={total - fade:.3f}:d={fade:.3f}" if fade > 0 else ""
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(narration)]
    if ambience:
        gain = noise_gain(ambience["noise"], ambience["level"])
        cmd += ["-f", "lavfi", "-i", f"anoisesrc=color={ambience['noise']}:sample_rate={SAMPLE_RATE}"
                                     f":amplitude=0.5:seed=7:duration={total:.3f}"]
        graph = (f"[0:a]apad=whole_dur={total:.3f}[v];[1:a]volume={gain:.2f}dB,afade=t=in:d=3[n];"
                 f"[v][n]amix=inputs=2:normalize=0:duration=longest{fade_out}[a]")
    else:
        graph = f"[0:a]apad=whole_dur={total:.3f}{fade_out}[a]"
    tmp = dest.with_name(f".{dest.stem}.{os.getpid()}.tmp.m4a")
    try:
        subprocess.run([*cmd, "-filter_complex", graph, "-map", "[a]", "-t", f"{total:.3f}", "-ac", "2", "-ar", "48000",
                        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(tmp)], check=True)
        replace_file(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_stamp(path: Path, stamp: Path, key: str) -> None:
    stamp.parent.mkdir(parents=True, exist_ok=True)
    st = path.stat()
    write_json(stamp, {"key": key, "size": st.st_size, "mtime": st.st_mtime_ns})


def clock(t: float) -> str:
    t = int(round(t))
    return f"{t // 3600} 小时 {t // 60 % 60} 分 {t % 60} 秒" if t >= 3600 else f"{t // 60} 分 {t % 60} 秒"


def build(episode: str, args: argparse.Namespace | None = None, verbose: bool = True) -> dict:
    """生成配音（可加氛围声）、字幕和时间线。"""
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        die("没有找到 ffmpeg，请先安装（例如 winget install Gyan.FFmpeg）")
    ep_dir = EPISODES_DIR / episode
    path = ep_dir / EPISODE_FILE
    md_path = find_script(episode, getattr(args, "script", None))
    if md_path is None or not md_path.exists():
        die(missing_script(episode))
    if not path.exists():
        ep_dir.mkdir(parents=True, exist_ok=True)
        write_json(path, new_episode(getattr(args, "voice", None), getattr(args, "rate", None)))
        print(f"已按默认设置新建 {rel(path)}（画面提示词是空的，可以运行 npm run ai -- {episode} 让大模型来写）")
    data = load_episode(path)
    validate(data)

    title, subtitle = titles_from_filename(md_path)
    voice = data.get("voice") or DEFAULT_VOICE
    rate = data.get("rate") or DEFAULT_RATE
    pauses = {**DEFAULT_PAUSES, **(data.get("pauses") or {})}
    pron = data.get("pronunciation") or {}
    ambience = data.get("ambience")
    if ambience:
        ambience = {"noise": ambience["noise"], "level": float(ambience.get("level", DEFAULT_AMBIENCE["level"]))}

    pieces = script_pieces(md_path)
    narr = {t: apply_pronunciation(t, pron) for _, texts in pieces for t in texts}
    synth_all([v[0] for v in narr.values()], voice, rate)
    clips = clip_infos([v[0] for v in narr.values()], voice, rate)

    # 先只排时间线：plan 记下配音怎么拼（数字是静音的采样数，文字是一句配音），真正拼接留到配音有改动时
    plan: list = []
    samples = 0

    def now() -> float:
        return samples / SAMPLE_RATE

    def silence(sec: float) -> None:
        nonlocal samples
        plan.append(int(round(sec * SAMPLE_RATE)))
        samples += plan[-1]

    captions: list[dict] = []
    chapters: list[dict] = []
    silence(pauses["start"])
    need = 0.0  # 下一句之前至少要停多久
    spoken = False
    pending: list[str] = []  # 还没开始讲的章节
    for unit, texts in pieces:
        if unit["kind"] == "chapter":
            pending.append(chapter_label(unit))
            need = max(need, pauses["chapter"])
        else:
            need = max(need, pauses["paragraph"])
        for i, text in enumerate(texts):
            if i:
                silence(pauses["line"])
            else:
                if spoken:
                    silence(need)
                chapters += [{"title": c, "start": round(now(), 3)} for c in pending]
                pending.clear()
                spoken = True
            tts_text, mapping = narr[text]
            length, words = clips[tts_text]
            t0 = now()
            plan.append(tts_text)
            samples += length
            captions.extend(line_captions(text, tts_text, mapping, words, t0, now()))
        need = pauses["chapter"] if unit["kind"] == "chapter" else 0.0
    speech = now()
    silence(pauses["end"])
    total = now()
    fade = min(pauses["end"], FADE_OUT)
    captions = finalize_captions(captions)

    ep_dir.mkdir(parents=True, exist_ok=True)
    audio = ep_dir / AUDIO_FILE
    narration = NARRATION_CACHE / f"{episode}.wav"
    narr_stamp = NARRATION_CACHE / f"{episode}.json"
    audio_stamp = NARRATION_CACHE / f"{episode}.audio.json"
    narr_key = hashlib.sha1(json.dumps([SAMPLE_RATE, TARGET_LUFS, TRUE_PEAK, voice, rate, plan],
                                       ensure_ascii=False).encode("utf-8")).hexdigest()
    audio_key = hashlib.sha1(json.dumps([MIX_VERSION, narr_key, ambience, round(total, 3), round(fade, 3)])
                             .encode("utf-8")).hexdigest()
    if narration_current(audio, audio_stamp, audio_key):
        print("配音和氛围声都没有改动，沿用上次的 audio.m4a")
    else:
        if narration_current(narration, narr_stamp, narr_key):
            print("人声没有改动，只重新混合氛围声")
        else:
            NARRATION_CACHE.mkdir(parents=True, exist_ok=True)
            write_narration(narration, plan, voice, rate)
            loudness = normalize_loudness(narration)
            if loudness is not None:
                print(f"人声响度：{loudness[0]:.1f} LUFS → {loudness[1]:.1f} LUFS")
            write_stamp(narration, narr_stamp, narr_key)
        print(f"正在生成音频（{clock(total)}）…", flush=True)
        mix_audio(narration, audio, ambience, total, fade)
        write_stamp(audio, audio_stamp, audio_key)

    width, height = SIZE
    image = find_image(episode)
    timeline = {
        "version": 2, "episode": episode, "title": title, "subtitle": subtitle,
        "width": width, "height": height, "fps": FPS, "duration": round(total, 3), "fadeOut": round(fade, 3),
        "audio": f"episodes/{episode}/{AUDIO_FILE}", "image": image, "titleInImage": bool(image_title(episode, image)),
        "captions": captions, "chapters": chapters,
    }
    write_if_changed(ep_dir / "timeline.json", json.dumps(timeline, ensure_ascii=False, indent=2) + "\n")
    write_if_changed(ep_dir / "captions.srt", "".join(
        f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['text']}\n\n" for i, c in enumerate(captions, 1)))
    write_if_changed(ep_dir / "captions.ass", ass_text(captions))
    register(episode, title)

    size = probe_size(ASSET_DIR / image) if image else None
    if size:
        ratio = (size[0] / size[1]) / (width / height)
        if abs(ratio - 1) > 0.15:
            print(f"注意：画面图片是 {size[0]}x{size[1]}，不是 9:16 竖图，会被裁掉一部分")
        elif min(size) < 0.6 * min(width, height):
            print(f"注意：画面图片只有 {size[0]}x{size[1]}，分辨率偏低，画面可能发糊")
    print()
    print(f"总时长 {clock(total)}（讲述约 {clock(speech)}），"
          f"{len(captions)} 条字幕" + (f"，{len(chapters)} 个章节" if chapters else "") + "，"
          + ("已有画面" if image else "还没有画面"))
    if verbose:
        print("已生成：audio.m4a、timeline.json、captions.srt、captions.ass")
        if not image:
            hint = "" if str(data.get("prompt") or "").strip() else f"（还没有画面提示词，先运行 npm run ai -- {episode}）"
            print(f"出图：npm run image -- {episode}{hint}，或者自己画好图存成 {rel(ep_dir / 'image.jpg')}")
        print(f"下一步：npm run dev 预览；满意后 npm run render -- {episode} 导出视频和封面")
    return {"image": bool(image), "duration": total}


def main() -> None:
    fix_stdio()
    parser = argparse.ArgumentParser(description="口播文案 → 配音（可加氛围声）+ 字幕 + 时间线")
    parser.add_argument("episode", help="集数编号，例如 001")
    parser.add_argument("--script", help="文案 .md 路径（默认自动找 texts/ 里以集数编号开头的 .md）")
    parser.add_argument("--voice", help=f"还没有 episode.json 时用的音色（默认 {DEFAULT_VOICE}）")
    parser.add_argument("--rate", help=f"还没有 episode.json 时用的语速，如 -10%%（默认 {DEFAULT_RATE.replace('%', '%%')}）")
    args = parser.parse_args()
    check_episode_id(args.episode)
    build(args.episode, args)


if __name__ == "__main__":
    main()
