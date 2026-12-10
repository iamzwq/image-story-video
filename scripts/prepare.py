# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2", "pypinyin>=0.55"]
# ///
"""用大模型做准备：纠正读音、设计这一集唯一的画面（画风 + 出图提示词），然后生成配音、字幕和时间线。

    npm run ai -- 002              读取 texts/ 里以 002 开头的 .md 文案
    npm run ai -- 002 --force      已经准备过时重新来一遍（读音和画面都重写，旧文件备份为 episode.bak.json）
    npm run ai -- 002 --cover      只重新设计画面，读音和其他设置不动

大模型在 .env 里配置（LLM_BASE_URL / LLM_API_KEY / LLM_MODEL），任何兼容 OpenAI 协议的服务都可以。
结果写进 public/episodes/002/episode.json：pronunciation（只影响配音）、imageStyle、visual、prompt。台词原文不会被改写。
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections.abc import Callable
from pathlib import Path

from pypinyin import Style, lazy_pinyin, pinyin
from pypinyin.contrib.tone_convert import to_tone3

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_episode import build  # noqa: E402
from core.cli import run_cli, UserError  # noqa: E402
from core.episode_json import (  # noqa: E402
    DEFAULT_NEGATIVE, DEFAULT_VOICE, episode_problem, is_prepared, load_episode, MAX_POSTER_TITLE, new_episode,
)
from core.fsutil import write_json  # noqa: E402
from core.image_files import find_image  # noqa: E402
from core.poster import STYLE_SUFFIX  # noqa: E402
from core.project import check_episode_id, EPISODE_FILE, EPISODES_DIR, rel, ROOT  # noqa: E402
from core.script_text import find_script, missing_script, script_pieces, titles_from_filename  # noqa: E402
from core.api_common import ApiError, LLMError, chat, llm_settings, missing_llm_vars  # noqa: E402
from core.envfile import env, load_env  # noqa: E402

PRONOUNCE_CHUNK_CHARS = 1500  # 长文案审校读音时的分块字数上限，避免遗漏后半段或输出截断
HANZI_RE = re.compile(r"[\u3007\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003134f]+")
# 核对数字念法时用：汉字数字和单位
CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "幺": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
CN_UNITS = {"十": 10, "百": 100, "千": 1000}
CN_BIG = {"万": 10_000, "亿": 100_000_000}
CN_NUMBER_RE = re.compile("[零〇一幺二两三四五六七八九十百千万亿]+")

PRONOUNCE_PROMPT = """你是播音审校，负责找出语音合成（TTS）容易读错的地方，写出正确的念法。替换只影响配音，字幕仍显示原文。

要列出两类：
一、容易读错的汉字词，只挑真正容易读错的：
1. 多音字在文中读的不是最常用的音，例如「禅让」的禅读 shàn。
2. 生僻字，以及读法特殊的古代人名、地名、官职、族名，例如「单于」读 chán yú、「冒顿」读 mò dú。
常用词、按常用读音就能读对的词都不要列，宁缺毋滥。
二、文中所有带阿拉伯数字的说法，都写成配音要念的汉字，免得 TTS 按符号乱念：
- 年份按习惯念：四位数逐位念，如「1949年」念「一九四九年」；三位数及以下按数值念，如「公元前221年」念「公元前二百二十一年」。
- 其他按口语念，例如「10%」念「百分之十」，「1/3」念「三分之一」，「3-5年」念「三到五年」，「8:30」念「八点三十」，「2个」念「两个」。
两类都没有就输出空列表。

每一项的字段：
- word：原文里的词或说法，必须与原文一字不差。汉字词至少两个字；数字要连同紧挨着的单位、符号一起写，如「221年」「10%」「3-5年」，不能只截取一个数的一部分。替换会作用到全文所有出现这个词的地方，所以它在每一处的念法都必须相同，做不到就换成更长的说法。
- pinyin：汉字词在文中的正确读音，用带声调符号的拼音，音节之间用空格隔开；数字的说法不用写，留空。
- say：替换文字，只用汉字。汉字词：读音与 pinyin 完全相同（包括声调），字数与 word 相同，尽量选只有一个读音的常用字，原本就能读对的字保留不变。数字的说法：写出配音要念的全部汉字，原文里的汉字原样保留。

只输出 JSON，不要输出解释，格式：
{"words":[{"word":"单于","pinyin":"chán yú","say":"蝉于"},{"word":"公元前221年","pinyin":"","say":"公元前二百二十一年"}]}"""

COVER_PROMPT = f"""你是图文口播视频的海报设计师。下面是一期视频的完整文案。整个视频只有一张竖版插画（9:16），它就是这期内容的封面海报：开头第一帧、平台封面和播放时的背景都是它，配音和字幕从头播到尾。请像设计电影海报或书籍封面一样设计这张图。

要求：
1. 先读懂这期内容讲的是什么、发生在什么时代和地方、给谁看、想营造什么情绪，再提炼出最能代表整期内容的视觉中心：核心人物、关键器物或象征意象，不要画成平铺直叙的情节插图。
2. 构图像海报：一个醒目的主体，前景、中景、远景层次分明，光影有戏剧性；主体和标题放在画面上半部，画面中部偏下到底部是色调统一、相对简洁的延伸背景（字幕会显示在那里）。
3. 画风要烘托内容的题材、时代和情绪基调，可以自由组合绘画媒介、技法和色彩。
4. name：画风名称，2–8 个字。
5. style：画风描述，40–80 字，写清楚绘画媒介和技法、笔触、主色调、质感和光线氛围。只写怎么画，不写画什么。不要写具体画家、动画公司或作品的名字；不要写纸张、画布、装裱、边框。
6. visual：画面说明，不超过 10 个字。
7. prompt：中文出图提示词，60–120 字，只描述画面内容：主体、动作、场景、时代细节（服饰、建筑、器物要符合对应的时代）、光线氛围和主体在画面中的位置。不要写画风、画面比例和标题文字（会统一追加）。除了海报标题，画面里不能出现其他文字、标语、牌匾、印章；抽象的概念要转化成具体可见的场景或象征物。
8. title：写在海报上的标题，2–{MAX_POSTER_TITLE} 个字，从视频标题里提炼最核心、最有记忆点的说法（例如「夏朝是怎么诞生的？中国第一个王朝的起源」写成「夏朝的诞生」），不要标点和引号。视频标题本来就不长时直接用。
9. titleStyle：标题字体的样式，10–25 字，写清楚字体和质感，要和画风、题材相配，例如「苍劲的金色毛笔行书」「圆润可爱的手绘字」「厚重的金属质感宋体字」。字要一眼能认出来，不要用篆书、草书、甲骨文这类难认的字体。

只输出 JSON，不要输出解释，格式：
{{"name":"……","style":"……","visual":"……","prompt":"……","title":"……","titleStyle":"……"}}"""


class PlanError(Exception):
    pass


def require_llm() -> tuple[str, str, str]:
    settings = llm_settings()
    if settings is None:
        raise UserError(
            f"还没有配置大模型：请在 .env 里填写 {'、'.join(missing_llm_vars())}（参考 .env.example）。\n"
            "  不想配置的话，也可以自己在 episode.json 里填写画面提示词（prompt）和画风（imageStyle）。"
        )
    return settings


def ask(settings: tuple[str, str, str], messages: list[dict]) -> str:
    try:
        return chat(settings, messages)
    except LLMError as err:
        raise PlanError(str(err)) from None
    except ApiError as err:
        raise UserError(f"调用大模型失败：{err}") from None


def extract_json(content: str):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.I)
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                pass
    raise PlanError("输出的不是合法 JSON")


def ask_json(cfg, system: str, user: str, check: Callable):
    """让大模型输出 JSON，交给 check 校验并返回 check 的结果。不合格时把问题告诉模型再试一次，两次都不行就抛出 PlanError。"""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    error = PlanError("没有结果")
    for _ in range(2):
        content = ""
        try:
            content = ask(cfg, messages)
            return check(extract_json(content))
        except PlanError as err:
            error = err
            if content:
                messages += [{"role": "assistant", "content": content},
                             {"role": "user", "content": f"上面的输出有问题：{err}。请按要求重新输出完整的 JSON。"}]
    raise error


def sample_text(text: str, limit: int) -> str:
    """文案超过 limit 字时按头、中、尾三段均匀采样，避免后半段的主要人物和剧情被直接截掉。"""
    if len(text) <= limit:
        return text
    part = max(200, (limit - 40) // 3)
    mid_start = max(part, (len(text) - part) // 2)
    return (f"{text[:part]}\n\n……（中段节选）……\n\n"
            f"{text[mid_start:mid_start + part]}\n\n……（后段节选）……\n\n{text[-part:]}")


def syllables(text: str) -> list[str]:
    """把拼音拆成音节，统一写成 chan2 这样的数字声调，轻声记为 5。"""
    return [to_tone3(s, neutral_tone_with_five=True) for s in re.split(r"[\s'’-]+", text.lower()) if s]


def same_sound(a: str, b: str) -> bool:
    """两个音节是否同音。词典对轻声的标法不统一，所以轻声和任何声调都算相同。"""
    ma, mb = re.fullmatch(r"([a-z]+)([1-5])", a), re.fullmatch(r"([a-z]+)([1-5])", b)
    return bool(ma and mb) and ma[1] == mb[1] and (ma[2] == mb[2] or "5" in (ma[2], mb[2]))


def cn_value(run: str) -> int:
    """汉字数字的数值：二百二十一 → 221；没有十、百、千、万、亿这些单位时按逐位念法算，一九四九 → 1949。"""
    if not any(c in CN_UNITS or c in CN_BIG for c in run):
        return int("".join(str(CN_DIGITS[c]) for c in run))
    total = section = number = 0
    for c in run:
        if c in CN_DIGITS:
            number = CN_DIGITS[c]
        elif c in CN_UNITS:
            section += (number or 1) * CN_UNITS[c]
            number = 0
        else:
            section += number
            if c == "亿":
                total = ((total + section) or 1) * CN_BIG[c]
            else:
                total += (section or (1 if total == 0 else 0)) * CN_BIG[c]
            section = number = 0
    return total + section + number


NUM_EXPR_RE = re.compile(r"(\d+)/(\d+)|(\d+(?:\.\d+)?)(%|‰)|\d+")


def expected_numbers(word: str) -> list[int]:
    """按中文口语朗读顺序提取 word 中的期望数字序列：
    分数 a/b 念作「b 分之 a」→ [b, a]；百分比 x% 念作「百分之 x」→ [100, ...x]；其余保持原顺序。"""
    want: list[int] = []
    for m in NUM_EXPR_RE.finditer(word):
        if m.group(1) is not None:  # 分数 a/b → 分母在前、分子在后
            want.extend((int(m.group(2)), int(m.group(1))))
        elif m.group(3) is not None:  # 百分号 / 千分号
            want.append(100 if m.group(4) == "%" else 1000)
            want.extend(int(d) for d in re.findall(r"\d+", m.group(3)))
        else:
            want.append(int(m.group(0)))
    return want


def number_reading_ok(word: str, say: str) -> bool:
    """核对数字说法的念法：原文里的汉字要按顺序原样保留，念出来的数要与原文按口语顺序一一对应。
    例如 公元前221年 → 公元前二百二十一年、1.5万人 → 一点五万人、3-5年 → 三到五年、10% → 百分之十、1/100 → 百分之一。"""
    pieces, pos, ok = [], 0, True
    for seg in HANZI_RE.findall(re.sub(r"\d+", " ", word)):
        i = say.find(seg, pos)
        if i < 0:
            ok = False
            break
        pieces.append(say[pos:i])
        pos = i + len(seg)
    if ok:
        pieces.append(say[pos:])
        got = [cn_value(run) for run in CN_NUMBER_RE.findall("、".join(pieces))]
        if expected_numbers(word) == got:
            return True
    # 兼容口语化大单位小数展开，例如 3.5万人 → 三万五千人（此时「万」被拆进了数字里）
    m = re.fullmatch(r"([^\d]*?)(\d+\.\d+)([万亿])([^\d]*)", word)
    if m and say.startswith(m.group(1)) and say.endswith(m.group(4)):
        mid = say[len(m.group(1)):len(say) - len(m.group(4)) if m.group(4) else len(say)]
        if CN_NUMBER_RE.fullmatch(mid):
            return round(float(m.group(2)) * CN_BIG[m.group(3)]) == cn_value(mid)
    return False


def number_isolated(word: str, text: str) -> bool:
    """数字说法在原文的每一处都不能紧挨着别的数字，否则替换会把一个数拆开（比如用 21年 去替换 221年 里的一段）。"""
    for m in re.finditer(re.escape(word), text):
        before = text[m.start() - 1] if m.start() else ""
        after = text[m.end()] if m.end() < len(text) else ""
        if (word[0].isdigit() and (before.isdigit() or before == ".")) or (
                word[-1].isdigit() and (after.isdigit() or after in ".%")):
            return False
    return True


def check_number(word: str, say: str, text: str) -> str | None:
    """检查一个带阿拉伯数字的说法，能用时返回 None，否则返回不采用的原因。"""
    if not HANZI_RE.fullmatch(say):
        return f"{word}→{say}：念法只能用汉字"
    if not number_isolated(word, text):
        return f"{word}：原文里它是更长数字的一部分，替换会把数字拆开，要连同前后的数字一起写"
    if word.isdigit() and text.count(word) > 1:
        return f"{word}：光是数字、在文中出现了好几次，各处念法可能不同，要连同单位一起写（如 {word}年）"
    if not number_reading_ok(word, say):
        return f"{word}→{say}：念出来的数和原文对不上，或者改动了原文里的字"
    return None


def check_pronunciation(obj, text: str) -> tuple[list[tuple[str, str, str]], list[str]]:
    """检查模型标出的读音，返回 ([(原词, 替换文字, 拼音)], 没有采用的说明)。
    汉字词：拼音要是字典里这几个字的读音之一，同音字的读音要和拼音一致，防止模型选错字、标错声调。
    带数字的说法：念出来的数要和原文对得上（拼音为空）。"""
    items = obj.get("words") if isinstance(obj, dict) else obj
    if not isinstance(items, list):
        raise PlanError("没有 words 数组")
    accepted: list[tuple[str, str, str]] = []
    rejected: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        word, say = str(item.get("word") or "").strip(), str(item.get("say") or "").strip()
        py = " ".join(str(item.get("pinyin") or "").split())
        if not word or not say or word not in text or any(w == word for w, _, _ in accepted):
            continue
        if any(ch.isdigit() for ch in word):
            reason = check_number(word, say, text)
            if reason:
                rejected.append(reason)
            else:
                accepted.append((word, say, ""))
            continue
        if len(word) < 2 or not HANZI_RE.fullmatch(word) or say == word or len(say) != len(word) or not HANZI_RE.fullmatch(say):
            continue
        want = syllables(py)
        readings = [pinyin(ch, style=Style.TONE3, heteronym=True, neutral_tone_with_five=True)[0] for ch in word]
        if len(want) != len(word) or not all(
                r == [ch] or any(same_sound(w, x) for x in r) for ch, w, r in zip(word, want, readings)):
            rejected.append(f"{word}（{py or '没有拼音'}）：拼音和字典里这几个字的读音对不上")
            continue
        if not all(same_sound(w, g) for w, g in zip(want, lazy_pinyin(say, style=Style.TONE3, neutral_tone_with_five=True))):
            rejected.append(f"{word}→{say}：「{say}」读 {' '.join(lazy_pinyin(say, style=Style.TONE))}，不是 {py}")
            continue
        accepted.append((word, say, py))
    return accepted, rejected


def split_text_chunks(text: str, max_chars: int) -> list[str]:
    """按行把长文案切成不超过 max_chars 字的若干块。"""
    if len(text) <= max_chars:
        return [text]
    chunks: list[str] = []
    buf: list[str] = []
    size = 0
    for line in text.splitlines():
        add = len(line) + (1 if buf else 0)
        if buf and size + add > max_chars:
            chunks.append("\n".join(buf))
            buf, size = [line], len(line)
        else:
            buf.append(line)
            size += add
    if buf:
        chunks.append("\n".join(buf))
    return chunks


def find_pronunciation(cfg, heading: str, text: str, warnings: list[str]) -> dict[str, str]:
    """让大模型标出容易读错的词和带数字的说法，返回写进 pronunciation 的 {原文: 配音念的文字}。
    长文案自动分块审校：每块先用全文做拼音/数字合法性校验，再跨块合并并排除有歧义的词，避免非法幻觉误杀正确建议。"""
    chunks = split_text_chunks(text, PRONOUNCE_CHUNK_CHARS)
    suffix = f"（分 {len(chunks)} 段审校）" if len(chunks) > 1 else ""
    print(f"正在用 {env('LLM_MODEL')} 找出容易读错的词和数字{suffix}…")
    valid_by_word: dict[str, tuple[str, str]] = {}  # word -> (say, pinyin)
    conflicts: set[str] = set()
    all_rejected: list[str] = []
    failed_chunks = 0
    for idx, chunk in enumerate(chunks, 1):
        part_tag = f"（第 {idx}/{len(chunks)} 段）" if len(chunks) > 1 else ""
        try:
            def check_part(obj):
                return check_pronunciation(obj, text)

            part_accepted, part_rejected = ask_json(
                cfg, PRONOUNCE_PROMPT, f"视频标题：{heading}{part_tag}\n\n文案：\n{chunk}", check_part,
            )
            for reason in part_rejected:
                if reason not in all_rejected:
                    all_rejected.append(reason)
            for w, s, p in part_accepted:
                if w in conflicts:
                    continue
                if w in valid_by_word and valid_by_word[w][0] != s:
                    del valid_by_word[w]
                    conflicts.add(w)
                else:
                    valid_by_word[w] = (s, p)
        except PlanError as err:
            failed_chunks += 1
            if len(chunks) == 1:
                warnings.append(f"没能让模型标出容易读错的词（{err}），pronunciation 是空的，需要的话自己补")
                return {}
            warnings.append(f"第 {idx}/{len(chunks)} 段读音审校失败（{err}），这一段可能需要自己检查读音")
    if failed_chunks == len(chunks):
        return {}
    accepted = [(w, s, p) for w, (s, p) in valid_by_word.items()]
    if conflicts:
        warnings.append(f"这些词在全文不同位置读法可能不同，未自动替换，建议用更长词组手动写进 pronunciation：{'、'.join(sorted(conflicts))}")
    if accepted:
        print("  配音时改读（字幕仍显示原文）："
              + "、".join(f"{w}→{s}" + (f"（{p}）" if p else "") for w, s, p in accepted))
    else:
        print("  没有找到需要纠正读音的词和数字")
    if all_rejected:
        warnings.append(f"这些读音建议没有采用，需要的话自己写进 pronunciation：{'；'.join(all_rejected)}")
    return {w: s for w, s, _ in accepted}


def check_cover(obj) -> dict:
    """返回 {name, imageStyle, visual, prompt, posterTitle, titleStyle}；画风末尾统一加上通用要求。"""
    if not isinstance(obj, dict):
        raise PlanError("输出的不是 JSON 对象")
    name = re.sub(r"\s+", "", str(obj.get("name") or "")).strip("「」『』“”\"'《》")[:12]
    style = " ".join(str(obj.get("style") or "").split()).rstrip("，。,.；; ")
    prompt = " ".join(str(obj.get("prompt") or "").split())
    title = re.sub(r"[\s\"'“”‘’「」『』《》：:，,。.！!？?、；;—…·]+", "", str(obj.get("title") or ""))
    title_style = " ".join(str(obj.get("titleStyle") or "").split()).rstrip("，。,.；; ")
    if len(style) < 15:
        raise PlanError("style 没有写，或者太短")
    if len(prompt) < 15:
        raise PlanError("prompt 没有写，或者太短")
    if not 2 <= len(title) <= MAX_POSTER_TITLE:
        raise PlanError(f"title 要 2–{MAX_POSTER_TITLE} 个字（现在是「{title}」）")
    return {"name": name, "imageStyle": f"{style[:200]}，{STYLE_SUFFIX}",
            "visual": str(obj.get("visual") or "").strip()[:16], "prompt": prompt[:400],
            "posterTitle": title, "titleStyle": title_style[:40]}


def design_cover(cfg, heading: str, text: str) -> dict:
    """让大模型按文案设计这一集的海报：画风 + 画面说明 + 出图提示词 + 海报标题和字体。"""
    print(f"正在用 {env('LLM_MODEL')} 设计封面海报…")
    try:
        cover = ask_json(cfg, COVER_PROMPT, f"视频标题：{heading}\n\n文案：\n{sample_text(text, 12000)}", check_cover)
    except PlanError as err:
        raise UserError(f"没能让大模型设计画面（{err}），可以重试一次，或者自己在 episode.json 里填写 imageStyle 和 prompt")
    print(f"  画风：{cover['name'] or '（没有名称）'}——{cover['imageStyle'].removesuffix('，' + STYLE_SUFFIX)}")
    print(f"  画面：{cover['visual']}——{cover['prompt']}")
    print(f"  标题：「{cover['posterTitle']}」，{cover['titleStyle'] or '（没有写字体）'}")
    return cover


def prepare(episode: str, md_path: Path, cover_only: bool = False, voice: str | None = None,
            rate: str | None = None) -> bool:
    """读音 + 画面，写进 episode.json（其他设置保留）。返回画面提示词有没有变。"""
    cfg = require_llm()
    ep_dir = EPISODES_DIR / episode
    path = ep_dir / EPISODE_FILE
    if path.exists():
        # 文件坏了也要能重新准备（网页上就是让用户这样修的）：备份坏文件，按默认设置重来
        try:
            data = load_episode(path)
            problem = episode_problem(data)
        except UserError as err:
            problem = str(err)
        if problem:
            shutil.copyfile(path, ep_dir / "episode.broken.json")
            print(f"注意：{rel(path)} 有问题，已备份为 episode.broken.json，按默认设置重新生成。问题是：{problem}")
            data = new_episode()
    else:
        data = new_episode()
    if voice:
        data["voice"] = voice
    if rate:
        data["rate"] = rate
    problem = episode_problem(data)  # 命令行传进来的音色、语速写错了，在调用大模型之前就说
    if problem:
        raise UserError(problem)
    title, subtitle = titles_from_filename(md_path)
    heading = f"{title}{'——' + subtitle if subtitle else ''}"
    full_text = "\n".join(t for _, ts in script_pieces(md_path) for t in ts)
    warnings: list[str] = []
    if not cover_only:
        data["pronunciation"] = find_pronunciation(cfg, heading, full_text, warnings)
    cover = design_cover(cfg, heading, full_text)
    keys = ("prompt", "imageStyle", "posterTitle", "titleStyle")
    changed = tuple(cover[k] for k in keys) != tuple(data.get(k) for k in keys)
    data.update(imageStyle=cover["imageStyle"], visual=cover["visual"], prompt=cover["prompt"],
                posterTitle=cover["posterTitle"], titleStyle=cover["titleStyle"])
    # 以前默认的负面提示词里有「文字」，会和画进图里的标题打架
    if data.get("negativePrompt", "").startswith("文字，字母，"):
        data["negativePrompt"] = DEFAULT_NEGATIVE
    ep_dir.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copyfile(path, ep_dir / "episode.bak.json")
    write_json(path, data)
    print(f"已写入 {rel(path)}" + ("（旧文件备份为 episode.bak.json）" if (ep_dir / "episode.bak.json").exists() else ""))
    if data.get("pronunciation") and not cover_only:
        print(f"改读的 {len(data['pronunciation'])} 处写在 pronunciation 里，建议在预览里听一下；读得不对就修改或删掉，"
              f"再运行 npm run voice -- {episode}")
    for w in warnings:
        print(f"注意：{w}")
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description="用大模型纠正读音、设计画面，然后生成配音和时间线")
    parser.add_argument("episode", help="集数编号，例如 002")
    parser.add_argument("--script", help="文案 .md 路径（默认自动找 texts/ 里以集数编号开头的 .md）")
    parser.add_argument("--force", action="store_true", help="已经准备过时重新来一遍（读音和画面都重写，旧文件备份）")
    parser.add_argument("--cover", action="store_true", help="只重新设计画面，读音和其他设置不动")
    parser.add_argument("--voice", help=f"配音音色（默认 {DEFAULT_VOICE}）")
    parser.add_argument("--rate", help="语速，如 -10%%（放慢时要写成 --rate=-10%%）")
    args = parser.parse_args()
    check_episode_id(args.episode)

    load_env(ROOT)
    require_llm()
    md_path = find_script(args.episode, args.script)
    if md_path is None or not md_path.exists():
        raise UserError(missing_script(args.episode))
    if not shutil.which("ffmpeg"):
        raise UserError("没有找到 ffmpeg，请先安装（例如 winget install Gyan.FFmpeg）")
    path = EPISODES_DIR / args.episode / EPISODE_FILE
    if path.exists() and not (args.force or args.cover):
        data = load_episode(path)
        if is_prepared(data) or data.get("pronunciation"):
            raise UserError(f"第 {args.episode} 集已经准备过了。要重新来一遍请加 --force（读音和画面都会重写，旧文件会备份）；"
                               "只想重新设计画面，请用 --cover")
    changed = prepare(args.episode, md_path, args.cover, args.voice, args.rate)
    build(args.episode, script=args.script, voice=args.voice, rate=args.rate)
    if changed and find_image(args.episode):
        print(f"画面提示词变了，已有的图片要重画才会用上：npm run image -- {args.episode} --force")


if __name__ == "__main__":
    run_cli(main)
