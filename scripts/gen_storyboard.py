# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2", "pypinyin>=0.55"]
# ///
"""用大模型把口播文案写成分镜（storyboard.json），然后自动配音、生成时间线和出图提示词。

    npm run storyboard -- 002            读取 texts/ 里以 002 开头的 .md 文案
    npm run storyboard -- 002 --force    已有分镜时重新生成（旧文件备份为 storyboard.bak.json）
    npm run storyboard -- 002 --images 12    整集用 12 张图（不加就约每 30 秒一张）
    npm run storyboard -- 002 --style    给已有的分镜按内容重新推荐画风（只改 imageStyle）

大模型在 .env 里配置（LLM_BASE_URL / LLM_API_KEY / LLM_MODEL），任何兼容 OpenAI 协议的服务都可以。
模型先按内容推荐画风、定角色表（戏份最重的几个人物和他们固定的外貌），再决定「哪几句合成一个画面」和每个画面的描述、提示词，
并标出容易读错的词和带数字的说法（写进 pronunciation，只影响配音）；台词原文由脚本保留，不会被改写。
各个画面的图片会从左到右拼成一幅横向长卷（16:9）。
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sys
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from pypinyin import Style, lazy_pinyin, pinyin
from pypinyin.contrib.tone_convert import to_tone3

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_episode as be  # noqa: E402
from api_common import ApiError, LLMError, chat, llm_settings, missing_llm_vars  # noqa: E402
from envfile import env, load_env  # noqa: E402

CHUNK_GROUPS = 12  # 单次分组请求的目标画面数上限
CHUNK_LINES = 50  # 单次分组请求的句子数上限（长视频少图时避免一次发上百句导致编号错乱）
CHUNK_CHARS = 2000  # 单次分组请求的台词字数上限
PRONOUNCE_CHUNK_CHARS = 1500  # 长文案审校读音时的分块字数上限，避免遗漏后半段或输出截断
MAX_CAST = 6  # 角色表最多几个角色；带参考图出图时每个角色要多画一张定妆图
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

STYLE_PROMPT = """你是图文口播视频的美术指导。下面是一期视频的完整文案，视频由若干张 AI 插画从左到右拼成的一幅横向长卷配上配音和字幕组成。请根据文案的题材、时代、地域、受众和情绪基调，给整集定一个统一的插画风格。

要求：
1. 先读懂这期内容讲的是什么、给谁看、想营造什么情绪，再推荐最能烘托它的画风。不必拘泥于常见的风格，可以自由组合绘画媒介、技法和色彩。
2. name：画风名称，2–8 个字。
3. style：画风描述，40–80 字，写清楚绘画媒介和技法、线条笔触、主色调、质感和光线氛围，让整组图看起来是同一幅长卷。用具体、能画出来的词，不要堆砌空泛的形容词。只写怎么画，不写画什么：不写具体的人物、场景、构图和画面比例。
4. 不要写具体画家、动画公司或作品的名字，也不要选漫画分格、海报、信息图这类容易画出文字和边框的形式。
5. 不要写纸张、画布、绢本、装裱、边框、纸边这类载体和装饰，只写画面本身怎么画：每张图都画出纸边或边框的话，拼成长卷后会有一道道竖缝。

只输出 JSON，不要输出解释，格式：
{"name":"……","style":"……"}"""

CAST_PROMPT = """你是插画的人物设计师。下面是一期图文口播视频的文案，视频由若干张插画从左到右拼成一幅长卷，每张图对应一段口播（张数见文案前面）。为了让主要人物在不同画面里长得一样，请挑出戏份最重、会在多张画面里出现的人物，给每个人物定一份固定的外貌设定。每个角色出图时可能要先画一张定妆图，所以宁少勿多。

要求：
1. 只列主角级的具体人物：文案围绕他展开、在多段内容里都是画面主体的有名有姓的人物（如秦始皇、魏忠贤），或贯穿多段内容的类型人物（如某个朝代的皇帝）。顺带一提、只在一两句里出场的人物，以及群臣、士兵、百姓这类群像都不要列，分镜里用文字描述就够了。数量不能超过文案前面给的上限，按戏份从多到少排列；没有就输出空列表。
2. 同一个称呼在文中指不同时代的不同人，而且都是主角级人物时（例如先讲东汉的皇帝，后讲明朝的皇帝），要拆成不同的角色，名字里写明时代或身份，例如「东汉少年皇帝」「明熹宗」。
3. name：角色名，2–10 个字，不能重复。分镜提示词会直接用这个名字指代人物。
4. look：外貌设定，40–80 字，只写看得见、而且在各个画面里都不变的特征：性别、年龄段、脸型五官、发型胡须、体型，以及服饰的款式、主色和标志性配饰。服饰要符合人物所处的历史时期。不写动作、表情、场景和画风。
5. 各角色的年龄、体型和服饰主色要有明显区别，一眼能分清。

只输出 JSON，不要输出解释，格式：
{"cast":[{"name":"东汉少年皇帝","look":"……"}]}"""

SYSTEM_PROMPT = """你是图文口播视频分镜师，负责把口播文案拆成画面。视频形式是「AI 配音 + 插画长卷 + 字幕」：每个画面是一张 AI 生成的横幅插画，所有画面按顺序从左到右拼成一幅长卷，播放时镜头沿长卷缓慢游走，讲到哪一段就停在哪一段。

任务：把编号的句子按顺序正好分成用户要求的组数，每组对应一个画面，并为每个画面写画面说明和出图提示词。

分组规则：
1. 只能把相邻的句子分在一组，按顺序覆盖全部句子，不能遗漏、重复或打乱。一句话不能拆开。
2. 必须正好分成用户要求的组数，各组时长尽量接近，在话题转折的地方换画面。

长卷规则（整集的画面要像一幅连续的长卷）：
1. 角色表里的人物出场时，prompt 里直接写角色名，不要再写他的长相和服饰（出图时会按角色表统一补上），例如「东汉少年皇帝端坐御座」。角色表以外的人物（群臣、士兵、百姓等）照常描述。
2. 同一段落里，台词没有明确换时代、地点或时间时，沿用上一个画面的地点、陈设和光线，不要每个画面换一种时段和光线。
3. 每个画面都用平视略俯的全景，人物和主要景物集中在画面中部，不要近景、特写和仰拍、俯瞰，让各段的地平线高度一致。
4. 画面左右两侧留给开阔的旷野、远山、河水或薄雾，便于和相邻画面衔接；prompt 里不要写左右两侧画什么（会统一追加）。
5. 每个画面只画一个时间、一个地点的连贯场景，不要分格、拼贴，也不要把不同时间、地点的场景拼进同一个画面。

每个画面的字段：
- from、to：这组起止句子的编号（包含两端）。
- visual：画面说明，不超过 10 个字。
- prompt：中文出图提示词，60–120 字：选这组台词里最核心、最有代表性的场景来画（台词较长时提炼最具概括力的核心意象与宏大场景，不要把每句话的细节硬塞进同一张图）。只描述画面内容：主体、动作、场景、时代细节（服饰、建筑、器物要符合对应的历史时期）、光线氛围。不要写画风和画面比例（会统一追加）。画面里不能出现文字、字母、标语、牌匾、印章；台词里的抽象概念要转化成具体可见的场景、人物动作或象征物。
- cast：画面里出现的角色表人物的名字，没有就写 []。

只输出 JSON，不要输出解释，格式：
{"scenes":[{"from":1,"to":3,"visual":"……","prompt":"……","cast":["……"]},{"from":4,"to":5,"visual":"……","prompt":"……","cast":[]}]}

示例（另一期视频的片段，角色表里有秦始皇、李斯，要求正好分成 2 组）：
1. [5.4s] 公元前221年，秦国灭掉了最后一个对手齐国，统一了天下。
2. [4.4s] 秦王嬴政觉得，自己的功业超过了传说中的三皇五帝，
3. [3.0s] 于是给自己定了一个新称号：皇帝。
4. [5.2s] 丞相李斯建议，不再分封诸侯，而是把全国分成郡县，由朝廷直接派官管理。
5. [2.8s] 秦始皇当场拍板同意。
输出：
{"scenes":[{"from":1,"to":3,"visual":"秦灭六国称帝","prompt":"战国末年的咸阳宫前广场，秦始皇立于高大的夯土台基上，台下黑色旌旗的秦军方阵与跪拜的群臣排列整齐，远处宫阙连绵，尘土未散，阴云中透出天光，平视略俯全景","cast":["秦始皇"]},{"from":4,"to":5,"visual":"李斯献策郡县","prompt":"咸阳宫外的高台上，李斯躬身捧着竹简进言，秦始皇抬手示意准奏，台下官吏手持符节整装待发，远处驿道通向连绵的城池，晨光斜照，平视略俯全景","cast":["秦始皇","李斯"]}]}"""

SINGLE_SCENE_PROMPT = """你是图文口播视频分镜师。视频形式是「AI 配音 + 插画长卷 + 字幕」：每个画面是一张 AI 生成的横幅插画，所有画面按顺序从左到右拼成一幅长卷。

任务：下面整段台词对应**同一张画面**，请为这段台词提炼出最核心、最有代表性的一个场景，写出画面说明和出图提示词（不需要对句子编号分组）。

长卷规则（整集的画面要像一幅连续的长卷）：
1. 角色表里的人物出场时，prompt 里直接写角色名，不要再写他的长相和服饰（出图时会按角色表统一补上）。角色表以外的人物照常描述。
2. 台词没有明确换时代、地点或时间时，尽量沿用上一个画面的地点、陈设和光线氛围。
3. 使用平视略俯的全景，人物和主要景物集中在画面中部，不要近景、特写和仰拍、俯瞰，保持地平线高度一致。
4. 画面左右两侧留给开阔的旷野、远山、河水或薄雾，便于和相邻画面衔接；prompt 里不要写左右两侧画什么（会统一追加）。
5. 只画一个时间、一个地点的连贯场景，不要分格、拼贴。台词较长时提炼最具概括力的核心场景与意象，不要试图把每句话的细节都堆进画面。

输出字段：
- visual：画面说明，不超过 10 个字。
- prompt：中文出图提示词，60–120 字，只描述画面内容：主体、动作、场景、时代细节、光线氛围。不要写画风和画面比例（会统一追加）。画面里不能出现文字、字母、标语、牌匾、印章。
- cast：画面里出现的角色表人物的名字，没有就写 []。

只输出 JSON，不要输出解释，格式：
{"visual":"……","prompt":"……","cast":["……"]}"""


class PlanError(Exception):
    pass


def require_llm() -> tuple[str, str, str]:
    settings = llm_settings()
    if settings is None:
        be.die(
            f"还没有配置大模型：请在 .env 里填写 {'、'.join(missing_llm_vars())}（参考 .env.example）。\n"
            "  不想配置的话，也可以直接让 AI 助手帮你写分镜，或运行 npm run voice 生成按时长分组的草稿。"
        )
    return settings


def ask(settings: tuple[str, str, str], messages: list[dict]) -> str:
    try:
        return chat(settings, messages)
    except LLMError as err:
        raise PlanError(str(err)) from None
    except ApiError as err:
        be.die(f"调用大模型失败：{err}")
        raise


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


def picked_cast(value, cast: dict[str, str] | None) -> list[str]:
    """模型填的 cast：只保留角色表里有的名字，去重。"""
    names = value if isinstance(value, list) else []
    return [n for n in dict.fromkeys(str(x).strip() for x in names) if n in (cast or {})]


def check_groups(obj, n: int, cast: dict[str, str] | None = None) -> list[dict]:
    groups = obj.get("scenes") if isinstance(obj, dict) else obj
    if not isinstance(groups, list) or not groups:
        raise PlanError("没有 scenes 数组")
    out, expected = [], 1
    for g in groups:
        if not isinstance(g, dict):
            raise PlanError("scenes 里的每一项都必须是对象")
        try:
            start, end = int(g.get("from")), int(g.get("to"))
        except (TypeError, ValueError):
            raise PlanError("每个画面都要有整数的 from 和 to") from None
        if start != expected:
            raise PlanError(f"第 {expected} 句没有被分组，或者分组重叠、顺序不对（某组从第 {start} 句开始）")
        if end < start or end > n:
            raise PlanError(f"分组 {start}–{end} 超出了句子范围 1–{n}")
        prompt = str(g.get("prompt") or "").strip()
        if not prompt:
            raise PlanError(f"第 {start}–{end} 句的画面缺少 prompt")
        out.append({"from": start, "to": end, "visual": str(g.get("visual") or "").strip()[:16],
                    "prompt": prompt, "cast": picked_cast(g.get("cast"), cast)})
        expected = end + 1
    if expected != n + 1:
        raise PlanError(f"第 {expected}–{n} 句没有被分组")
    return out


def fallback_groups(lines: list[tuple[str, float]], count: int) -> list[dict]:
    return [{"from": a, "to": b, "visual": "", "prompt": "", "cast": []}
            for a, b in be.even_groups([d for _, d in lines], count)]


def cast_listing(cast: dict[str, str]) -> str:
    if not cast:
        return "角色表：无（cast 都写 []）"
    return "角色表（prompt 里用这些名字指代人物，cast 只能填这些名字）：\n" + "\n".join(f"- {n}：{look}" for n, look in cast.items())


def sample_text(text: str, limit: int) -> str:
    """文案超过 limit 字时按头、中、尾三段均匀采样，避免后半段的主要人物和剧情被直接截掉。"""
    if len(text) <= limit:
        return text
    part = max(200, (limit - 40) // 3)
    mid_start = max(part, (len(text) - part) // 2)
    return (f"{text[:part]}\n\n……（中段节选）……\n\n"
            f"{text[mid_start:mid_start + part]}\n\n……（后段节选）……\n\n{text[-part:]}")


def build_context(heading: str, sections: list[tuple[str, dict | None, list[tuple[str, float]]]], full_text: str) -> str:
    """发给分镜模型的全篇上下文：短文附全文；长文（>3500 字）给章节大纲与每段首尾摘录，避免把几千字重复发多遍。"""
    if len(full_text) <= 3500:
        return f"视频标题：{heading}\n完整文案（只用来理解上下文）：\n{full_text}"
    outline = []
    for name, _, lines in sections:
        if not lines:
            continue
        texts = [t for t, _ in lines]
        snippet = " ".join(texts[:2])
        if len(texts) > 3:
            snippet += f" …… {texts[-1]}"
        outline.append(f"- {name}（{len(texts)} 句）：{snippet[:220]}")
    return f"视频标题：{heading}\n全篇结构概览（只用来理解上下文）：\n" + "\n".join(outline)[:3200]


def check_single(obj, cast: dict[str, str] | None = None) -> dict:
    if not isinstance(obj, dict):
        raise PlanError("输出的不是 JSON 对象")
    # 兼容模型偶尔仍按 {"scenes":[{...}]} 返回
    if "prompt" not in obj and isinstance(obj.get("scenes"), list) and obj["scenes"] and isinstance(obj["scenes"][0], dict):
        obj = obj["scenes"][0]
    prompt = str(obj.get("prompt") or "").strip()
    if not prompt:
        raise PlanError("缺少 prompt")
    return {
        "visual": str(obj.get("visual") or "").strip()[:16],
        "prompt": prompt,
        "cast": picked_cast(obj.get("cast"), cast),
    }


def plan_single(cfg, ctx: str, section: str, lines: list[tuple[str, float]], warnings: list[str],
                cast: dict[str, str] | None = None, prev: dict | None = None) -> dict:
    """整段台词只画 1 张图时直接让模型提炼画面，不要求对句子编号分组，避免长段漏句或编号错乱。"""
    total_sec = sum(d for _, d in lines)
    body = sample_text("\n".join(t for t, _ in lines), 3500)
    prev_line = f"上一个画面：{prev.get('visual', '')}：{prev['prompt']}\n" if prev and prev.get("prompt") else ""
    user = (f"{ctx}\n\n{cast_listing(cast or {})}\n\n当前段落：{section}（共 {len(lines)} 句，约 {total_sec:.0f} 秒，整段共用 1 张画面）\n"
            f"{prev_line}\n台词内容：\n{body}")
    try:
        res = ask_json(cfg, SINGLE_SCENE_PROMPT, user, lambda obj: check_single(obj, cast))
        return {"from": 1, "to": len(lines), **res}
    except PlanError as err:
        warnings.append(f"「{section}」没能让模型生成画面描述（{err}），提示词需要补写")
        return {"from": 1, "to": len(lines), "visual": "", "prompt": "", "cast": []}


def plan_chunk(cfg, ctx: str, section: str, lines: list[tuple[str, float]], warnings: list[str], count: int,
               cast: dict[str, str] | None = None, prev: dict | None = None) -> list[dict]:
    """让大模型把一段句子正好分成 count 组、写提示词。
    prev 是本段里紧挨着这些句子的上一个画面，模型据此沿用地点和光线。"""
    if count == 1:
        return [plan_single(cfg, ctx, section, lines, warnings, cast, prev)]
    listing = "\n".join(f"{i}. [{d:.1f}s] {t}" for i, (t, d) in enumerate(lines, 1))
    prev_line = f"上一个画面：{prev.get('visual', '')}：{prev['prompt']}\n" if prev and prev.get("prompt") else ""
    user = (f"{ctx}\n\n{cast_listing(cast or {})}\n\n当前段落：{section}\n{prev_line}\n"
            f"请把下面 {len(lines)} 句正好分成 {count} 组（编号只在本段内有效）：\n{listing}")

    def check(obj) -> list[dict]:
        groups = check_groups(obj, len(lines), cast)
        if len(groups) != count:
            raise PlanError(f"要求正好分成 {count} 组，实际分成了 {len(groups)} 组")
        return groups

    try:
        return ask_json(cfg, SYSTEM_PROMPT, user, check)
    except PlanError as err:
        last_error = str(err)
    if len(lines) >= 2 and count >= 2:
        half = max(1, min(len(lines) - 1, len(lines) // 2))
        first, second = lines[:half], lines[half:]
        n1, n2 = be.allocate_images(count, [[d for _, d in first], [d for _, d in second]])
        head = plan_chunk(cfg, ctx, section, first, warnings, n1, cast, prev)
        tail = plan_chunk(cfg, ctx, section, second, warnings, n2, cast, head[-1] if head else prev)
        return head + [{**g, "from": g["from"] + half, "to": g["to"] + half} for g in tail]
    warnings.append(f"「{section}」有 {len(lines)} 句没能让模型分好（{last_error}），已按时长自动分组，提示词需要补写")
    return fallback_groups(lines, count)


def chunk_section(lines: list[tuple[str, float]], want: int) -> list[tuple[list[tuple[str, float]], int]]:
    """把一段的句子切成几次请求，返回 [(句子, 这次要分成的组数)]。want 是这一段的画面数。
    除了画面数，也受单次句子数（CHUNK_LINES）和字数（CHUNK_CHARS）约束，避免长视频少图时一次发上百句导致编号出错。
    先定好每批分配的图数，再按图数比例切分时长，确保最终每张图的停留时长均匀。"""
    if want <= 1:
        return [(lines, 1)]
    total_chars = sum(len(t) for t, _ in lines)
    parts = min(
        want,
        len(lines),
        max(
            math.ceil(want / CHUNK_GROUPS),
            math.ceil(len(lines) / CHUNK_LINES),
            math.ceil(total_chars / CHUNK_CHARS),
        ),
    )
    if parts <= 1:
        return [(lines, want)]
    base, rem = divmod(want, parts)
    counts = [base + (1 if k < rem else 0) for k in range(parts)]
    ranges = be.weighted_groups([d for _, d in lines], counts)
    chunks = [lines[a - 1:b] for a, b in ranges]
    return list(zip(chunks, counts))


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


def check_style(obj) -> tuple[str, str]:
    """返回 (画风名称, 写进 imageStyle 的完整画风)；末尾统一加上长卷的构图要求，保证各张图能拼接、图里不出字。"""
    if not isinstance(obj, dict):
        raise PlanError("输出的不是 JSON 对象")
    name = re.sub(r"\s+", "", str(obj.get("name") or "")).strip("「」『』“”\"'《》")[:12]
    style = " ".join(str(obj.get("style") or "").split()).rstrip("，。,.；; ")
    if len(style) < 15:
        raise PlanError("style 没有写，或者太短")
    return name, f"{style[:200]}，{be.STYLE_SUFFIX}"


def design_style(cfg, heading: str, text: str, warnings: list[str], on_fail: str) -> str | None:
    """让大模型按文案的题材、时代和基调推荐一个画风，返回写进 imageStyle 的完整画风；没推荐出来时返回 None，
    并把 on_fail（接下来怎么办）写进提醒。"""
    print(f"正在用 {env('LLM_MODEL')} 按内容推荐画风…")
    try:
        name, style = ask_json(cfg, STYLE_PROMPT, f"视频标题：{heading}\n\n文案：\n{sample_text(text, 12000)}", check_style)
    except PlanError as err:
        warnings.append(f"没能让模型推荐画风（{err}），{on_fail}")
        return None
    print(f"  画风：{name or '（没有名称）'}——{style.removesuffix('，' + be.STYLE_SUFFIX)}")
    return style


def clean_name(value) -> str:
    """模型写的角色名、人物名：去掉空白和外面的引号，半角括号换成全角。"""
    name = re.sub(r"\s+", "", str(value or "")).strip("「」『』“”\"'《》")
    return name.replace("(", "（").replace(")", "）")


def cast_limit(image_count: int) -> int:
    """角色表的上限：长视频图少（如 7–8 张）时也允许保留 3–4 个核心主角，最多 MAX_CAST（6）个。"""
    return min(MAX_CAST, max(3 if image_count >= 5 else 1, image_count // 2))


def check_cast(obj, limit: int = MAX_CAST) -> dict[str, str]:
    """返回 {角色名: 外貌设定}，最多 limit 个（模型按戏份排好了序，多出来的从后面去掉）。"""
    items = obj.get("cast") if isinstance(obj, dict) else obj
    if not isinstance(items, list):
        raise PlanError("没有 cast 数组")
    cast: dict[str, str] = {}
    stems: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        name = clean_name(item.get("name"))
        look = " ".join(str(item.get("look") or "").split())[:160]
        stem = be.cast_filename(name)
        if not name or not look or len(name) > 12 or stem in stems:
            continue
        stems.add(stem)
        cast[name] = look
        if len(cast) == limit:
            break
    return cast


def design_cast(cfg, heading: str, text: str, image_count: int, warnings: list[str]) -> dict[str, str]:
    """让大模型列出戏份最重的几个人物并固定外貌，返回 {角色名: 外貌设定}。"""
    limit = cast_limit(image_count)
    print(f"正在用 {env('LLM_MODEL')} 设计角色表（主要人物和他们固定的外貌，最多 {limit} 个）…")
    user = f"视频标题：{heading}\n画面张数：{image_count}\n角色上限：{limit} 个\n\n文案：\n{sample_text(text, 12000)}"
    try:
        cast = ask_json(cfg, CAST_PROMPT, user, lambda obj: check_cast(obj, limit))
    except PlanError as err:
        warnings.append(f"没能让模型设计角色表（{err}），cast 是空的，同一人物在不同画面里可能长得不一样")
        return {}
    print(f"  角色表：{'、'.join(cast)}" if cast else "  文案里没有需要固定形象的人物")
    return cast


def consistency_hint(episode: str, scenes: list[dict]) -> str | None:
    """挑出场最多的角色，建议先带参考图只出几张有他的画面，看看人物是否前后一致。"""
    counts = Counter(n for sc in scenes for n in sc.get("cast", []))
    if not counts:
        return None
    name = counts.most_common(1)[0][0]
    ids = [sc["id"] for sc in scenes if name in sc.get("cast", [])][:3]
    return (f"想让人物前后更一致，可以带参考图出图（加 --refs，先画角色定妆图，每张图多约 0.05 元）；"
            f"先只出 {name} 出场的几张看看：npm run images -- {episode} --refs --only {','.join(ids)}")


def restyle_storyboard(episode: str) -> bool:
    """给已有的分镜按内容重新推荐画风，只改 imageStyle，旧文件备份为 storyboard.bak.json。返回画风有没有变。"""
    cfg = require_llm()
    ep_dir = be.EPISODES_DIR / episode
    sb_path = ep_dir / "storyboard.json"
    sb = be.load_storyboard(sb_path)
    be.validate(sb)
    heading = f"{sb.get('title', '')}{'——' + sb['subtitle'] if sb.get('subtitle') else ''}"
    full_text = "\n".join(t for sc in sb["scenes"] for t in sc.get("lines", []))
    warnings: list[str] = []
    style = design_style(cfg, heading, full_text, warnings, on_fail="画风没有改动")
    changed = bool(style) and style != sb.get("imageStyle")
    if changed:
        sb["imageStyle"] = style
        shutil.copyfile(sb_path, ep_dir / "storyboard.bak.json")
        be.write_json(sb_path, sb)
        print("已更新画风，旧分镜备份为 storyboard.bak.json")
    elif style:
        print("和现在的画风一样，分镜没有改动")
    for w in warnings:
        print(f"注意：{w}")
    return changed


def create_storyboard(episode: str, md_path: Path, voice: str, rate: str, image_count: int | None = None,
                      fps: int | None = None) -> int:
    """标出容易读错的词和数字 → 推荐画风、定角色表 → 配音（用于统计时长）→ 大模型分组写提示词 → 写入 storyboard.json。
    返回原本就在 images 里的图片数。image_count 是整集的画面数（--images），为空时大约每 30 秒一张。"""
    cfg = require_llm()
    ep_dir = be.EPISODES_DIR / episode
    sb_path = ep_dir / "storyboard.json"
    pieces = be.script_pieces(md_path)
    if image_count is not None:  # 先检查张数，免得调用了大模型才发现不行
        sizes = [0]
        for unit, texts in pieces:
            if unit["kind"] == "chapter":
                sizes.append(0)
            else:
                sizes[-1] += len(texts)
        be.check_image_count(image_count, [n for n in sizes if n])
    title, subtitle = be.titles_from_filename(md_path)
    heading = f"{title}{'——' + subtitle if subtitle else ''}"
    full_text = "\n".join(t for _, ts in pieces for t in ts)
    warnings: list[str] = []
    pron = find_pronunciation(cfg, heading, full_text, warnings)
    style = design_style(cfg, heading, full_text, warnings,
                         on_fail=f"imageStyle 先空着，出图前运行 npm run storyboard -- {episode} --style 再推荐一次，或者自己填写")
    # 按替换读音后的文字合成，和之后 voice 用的缓存一致，不会重复合成
    spoken = {t: be.apply_pronunciation(t, pron)[0] for _, ts in pieces for t in ts}
    be.synth_all(list(spoken.values()), voice, rate)
    be.clip_infos(list(spoken.values()), voice, rate)

    # 按章节切段：每段是 (段落名, 章节单元或 None, [(句子, 时长)])
    sections: list[tuple[str, dict | None, list[tuple[str, float]]]] = []
    current: list[tuple[str, float]] = []
    name, chapter_unit = "开场", None
    for unit, texts in pieces:
        if unit["kind"] == "chapter":
            sections.append((name, chapter_unit, current))
            label = f"{unit['kicker']}：{unit['title']}" if unit["kicker"] else unit["title"]
            name, chapter_unit, current = label, {"unit": unit, "texts": texts}, []
        else:
            current += [(t, be.line_duration(spoken[t], voice, rate)) for t in texts]
    sections.append((name, chapter_unit, current))

    non_empty = [idx for idx, (_, _, lines) in enumerate(sections) if lines]
    spans = [[d for _, d in sections[idx][2]] for idx in non_empty]
    total_images = image_count or be.auto_image_count(spans)
    # 角色表的上限看画面张数，所以等配音算出时长、定好张数后再设计
    cast = design_cast(cfg, heading, full_text, total_images, warnings)
    ctx = build_context(heading, sections, full_text)

    scenes: list[dict] = []
    n_img = n_ch = 0
    if total_images < len(spans):
        # 章节段数多于图片张数：合并相邻较短段落共用同一张画，章节卡全部保留
        merged = be.merge_sections(spans, total_images)
        print(f"正在用 {env('LLM_MODEL')} 写分镜（{len(spans)} 段内容共用 {total_images} 张画，按合并组逐幅生成）…")
        planned: dict[int, tuple[str, int, dict]] = {}
        for call, group in enumerate(merged, 1):
            n_img += 1
            base_id = f"S{n_img:02d}"
            sec_indices = [non_empty[gi] for gi in group]
            group_label = " + ".join(sections[si][0] for si in sec_indices)
            group_lines = [line for si in sec_indices for line in sections[si][2]]
            started = time.time()
            # 每组已跨越独立章节，不把上一章的地点光线强行带到下一章
            res = plan_single(cfg, ctx, group_label, group_lines, warnings, cast, prev=None)
            for pos, si in enumerate(sec_indices):
                planned[si] = (base_id, pos, res)
            print(f"  [{call}/{len(merged)}] {group_label}：{len(group_lines)} 句 → {base_id}（{time.time() - started:.0f} 秒）")
        for si, (_, chapter, lines) in enumerate(sections):
            if chapter:
                n_ch += 1
                scenes.append(be.chapter_scene(n_ch, chapter["unit"], chapter["texts"]))
            if not lines:
                continue
            base_id, pos, res = planned[si]
            if pos == 0:
                scene: dict = {"id": base_id, "visual": res["visual"], "prompt": res["prompt"]}
                if res["cast"]:
                    scene["cast"] = res["cast"]
                scene["lines"] = [t for t, _ in lines]
                scenes.append(scene)
            else:
                scenes.append({"id": f"{base_id}-{pos + 1}", "imageFrom": base_id,
                               "visual": res["visual"], "lines": [t for t, _ in lines]})
    else:
        allocated = be.allocate_images(total_images, spans)
        wants = iter(allocated)
        batches = [(sec_name, chapter, chunk_section(lines, next(wants)) if lines else [])
                   for sec_name, chapter, lines in sections]
        total_calls = sum(len(chunks) for _, _, chunks in batches)
        print(f"正在用 {env('LLM_MODEL')} 写分镜（共 {total_calls} 段，每段通常需要 10–60 秒）…")
        call = 0
        for sec_name, chapter, chunks in batches:
            if chapter:
                n_ch += 1
                scenes.append(be.chapter_scene(n_ch, chapter["unit"], chapter["texts"]))
            prev = None  # 本段的上一个画面，让模型沿用地点和光线
            for chunk, count in chunks:
                call += 1
                started = time.time()
                groups = plan_chunk(cfg, ctx, sec_name, chunk, warnings, count, cast, prev)
                for g in groups:
                    n_img += 1
                    scene = {"id": f"S{n_img:02d}", "visual": g["visual"], "prompt": g["prompt"]}
                    if g["cast"]:
                        scene["cast"] = g["cast"]
                    scene["lines"] = [t for t, _ in chunk[g["from"] - 1:g["to"]]]
                    scenes.append(scene)
                    prev = scene
                print(f"  [{call}/{total_calls}] {sec_name}：{len(chunk)} 句 → {len(groups)} 个画面（{time.time() - started:.0f} 秒）")

    ep_dir.mkdir(parents=True, exist_ok=True)
    stale_images = be.count_images(ep_dir)
    if sb_path.exists():
        shutil.copyfile(sb_path, ep_dir / "storyboard.bak.json")
        print("旧分镜已备份为 storyboard.bak.json")
    be.write_json(sb_path, be.new_storyboard(md_path, voice, rate, scenes, pron, cast, style, fps=fps))
    images = [s for s in scenes if be.is_own_image(s)]
    seconds = sum(d for _, _, lines in sections for _, d in lines) / len(images)
    print(f"已写好分镜：{be.rel(sb_path)}（{len(images)} 个画面，拼成一幅长卷，平均每张约 {seconds:.0f} 秒）")
    if cast:
        print(f"角色表写在 storyboard.json 的 cast 里（{len(cast)} 个角色），出图时角色外貌用文字写进提示词")
    if pron:
        print(f"上面改读的 {len(pron)} 处写在 storyboard.json 的 pronunciation 里，建议在预览里听一下；"
              f"读得不对就修改或删掉，再运行 npm run voice -- {episode}")
    for w in warnings:
        print(f"注意：{w}")
    return stale_images


def find_md(episode: str, script: str | None) -> Path:
    md_path = be.find_script(episode, script)
    if md_path is None or not md_path.exists():
        be.die(be.missing_script(episode))
    return md_path


def main() -> None:
    be.fix_stdio()
    parser = argparse.ArgumentParser(description="用大模型把口播文案写成分镜")
    parser.add_argument("episode", help="集数编号，例如 002")
    parser.add_argument("--script", help="文案 .md 路径（默认自动找 texts/ 里以集数编号开头的 .md）")
    parser.add_argument("--force", action="store_true", help="已有 storyboard.json 时重新生成（旧文件会备份）")
    parser.add_argument("--voice", default="zh-CN-YunxiNeural", help="配音音色")
    parser.add_argument("--rate", default="+5%", help="语速，如 +5%% 或 -10%%")
    parser.add_argument("--images", type=int, help="整集用这么多张图，不加就约每 30 秒一张")
    parser.add_argument("--fps", type=int, help=f"帧率（15–60，默认 {be.DEFAULT_FPS}，也可在 .env 用 VIDEO_FPS 设置）")
    parser.add_argument("--style", action="store_true", help="给已有的分镜按内容重新推荐画风，只改 imageStyle（旧文件会备份）")
    args = parser.parse_args()
    be.check_episode_id(args.episode)
    be.check_fps(args.fps)

    load_env(be.ROOT)
    require_llm()
    sb_path = be.EPISODES_DIR / args.episode / "storyboard.json"
    if args.style:
        if args.force:
            be.die("--style 只改现有分镜的画风，--force 按文案全部重写，不能一起用")
        if not sb_path.exists():
            be.die(f"还没有 {be.rel(sb_path)}：直接运行 npm run storyboard -- {args.episode} 即可，新写的分镜自带画风")
        if not shutil.which("ffmpeg"):
            be.die("没有找到 ffmpeg，请先安装（例如 winget install Gyan.FFmpeg）")
        if restyle_storyboard(args.episode):
            be.build(args.episode)
            print(f"已有的图片要重画才会用上新画风（会重新收费），全部重画：npm run images -- {args.episode} --force")
        return
    if sb_path.exists() and not args.force:
        be.die(f"{be.rel(sb_path)} 已经存在。要用 AI 重新生成请加 --force（旧文件会备份为 storyboard.bak.json）；"
               f"只想重新推荐画风、保留现有分镜，请用 --style")
    md_path = find_md(args.episode, args.script)
    if not shutil.which("ffmpeg"):
        be.die("没有找到 ffmpeg，请先安装（例如 winget install Gyan.FFmpeg）")

    stale_images = create_storyboard(args.episode, md_path, args.voice, args.rate, args.images, fps=args.fps)
    be.build(args.episode)
    print(f"建议先打开 {be.rel(sb_path.with_name('prompts.md'))} 看一遍画面描述，不满意的地方可以直接改 storyboard.json 或让 AI 改。")
    hint = consistency_hint(args.episode, be.load_storyboard(sb_path)["scenes"])
    if hint:
        print(hint)
    if stale_images:
        be.warn_stale_images(args.episode, stale_images)


if __name__ == "__main__":
    main()
