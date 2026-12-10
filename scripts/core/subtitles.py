"""字幕：按逐词时间戳把每句切成一行一条的字幕，输出 SRT 和导出时烧进画面的 ASS。"""
from __future__ import annotations

import math

from .project import CONFIG, SIZE
from .script_text import BREAK_CHARS, CLOSERS, PUNCT, TRAILING

CAPTION_MAX = 15  # 每条字幕最多显示的字数

# 字幕样式，网页预览的 src/components/Captions.tsx 也读这几个值
CAPTION_SIZE = CONFIG["caption"]["size"]
CAPTION_WIDTH = CONFIG["caption"]["maxWidth"]
CAPTION_Y = CONFIG["caption"]["y"]

# libass 的字号是字体的行高（思源黑体约 1.448 倍字身），换算成和 CSS 一样大的字
ASS_FONT_SCALE = 1.448
CAPTION_FONT = "Noto Sans SC"  # public/fonts/NotoSansSC-Bold.otf 的字体名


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


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def srt_text(captions: list[dict]) -> str:
    """SRT 字幕文件，给上传平台、剪辑软件用。"""
    return "".join(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['text']}\n\n"
                   for i, c in enumerate(captions, 1))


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
