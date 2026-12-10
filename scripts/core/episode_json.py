"""每集的设置文件 episode.json：读、检查格式、补齐默认值。"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from .cli import UserError
from .project import CONFIG, rel

DEFAULT_VOICE = CONFIG["voice"]["default"]
DEFAULT_RATE = CONFIG["voice"]["rate"]

# edge-tts 的音色名（如 zh-CN-YunxiNeural）和语速（如 -10%）的写法
VOICE_RE = re.compile(r"[a-z]{2,3}-[A-Z]{2}(?:-[A-Za-z]+)?-[A-Za-z]+Neural")
RATE_RE = re.compile(r"[+-]\d{1,3}%")
DEFAULT_PAUSES = dict(CONFIG["pauses"]["presets"][CONFIG["pauses"]["default"]])
MAX_PAUSE = 30.0

# 氛围声由 ffmpeg 现场生成，没有版权问题：brown 棕噪（低沉，像远处的瀑布）、pink 粉噪（柔和，像细雨）
NOISES = tuple(CONFIG["ambience"]["noises"])
DEFAULT_AMBIENCE = dict(CONFIG["ambience"]["defaultOn"])
AMBIENCE_LEVELS = tuple(float(v) for v in CONFIG["ambience"]["levelRange"])
MAX_POSTER_TITLE = CONFIG["poster"]["maxTitle"]  # 画进图里的海报标题最多几个字，太长容易写错

# 负面提示词：只有支持它的生图接口（如千问生图）会用到，也可以粘贴到网页工具的「不希望出现」一栏
DEFAULT_NEGATIVE = "水印，印章，签名，标志，边框，低画质，模糊，畸形的手，错别字"


def load_episode(path: Path) -> dict:
    """读出 episode.json 的原始内容（不检查各项的格式）。要改了再写回时用它：里面不认识的字段也会原样保留。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as err:
        raise UserError(
            f"{rel(path)} 格式有误（第 {err.lineno} 行第 {err.colno} 列）：{err.msg}\n"
            "  常见原因：漏了或多了逗号、引号没配对、用了中文引号包裹字段名。也可以让 AI 帮你修好这个文件。"
        ) from None
    except (OSError, UnicodeDecodeError) as err:
        raise UserError(f"读不出 {rel(path)}：{err}") from None
    if not isinstance(data, dict):
        raise UserError(f"{rel(path)} 的内容应该是一个对象（{{...}}）")
    return data


def read_episode(path: Path) -> Episode:
    """读 episode.json 并检查格式，补齐默认值。格式不对时抛出 UserError。"""
    data = load_episode(path)
    problem = episode_problem(data)
    if problem:
        raise UserError(problem)
    return Episode.from_dict(data)


def is_prepared(data: dict) -> bool:
    """有没有画面提示词：有了才能出图，网页上的进度也按它算。"""
    return bool(str(data.get("prompt") or "").strip())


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


@dataclass(frozen=True)
class Episode:
    """检查过格式、补齐了默认值的 episode.json，配音和出图都读它。
    要改了再写回时用 load_episode 读出的原始 dict，里面可能有这里不认识、但要原样保留的字段。"""
    voice: str
    rate: str
    pauses: dict[str, float]
    pronunciation: dict[str, str]
    ambience: dict | None  # {"noise": "brown", "level": -18.0}，None 是不要氛围声
    prompt: str
    image_style: str
    poster_title: str
    title_style: str
    negative_prompt: str

    @classmethod
    def from_dict(cls, data: dict) -> Episode:
        """data 要先通过 episode_problem 的检查。"""
        amb = data.get("ambience")
        return cls(
            voice=data.get("voice") or DEFAULT_VOICE,
            rate=data.get("rate") or DEFAULT_RATE,
            pauses={**DEFAULT_PAUSES, **(data.get("pauses") or {})},
            pronunciation=data.get("pronunciation") or {},
            ambience={"noise": amb["noise"], "level": float(amb.get("level", DEFAULT_AMBIENCE["level"]))} if amb else None,
            prompt=(data.get("prompt") or "").strip(),
            image_style=data.get("imageStyle") or "",
            poster_title=clean_poster_title(data),
            title_style=data.get("titleStyle") or "",
            negative_prompt=data.get("negativePrompt") or DEFAULT_NEGATIVE,
        )


def episode_problem(data) -> str | None:
    """episode.json 的格式问题，没问题返回 None。命令行和网页保存时都按这个检查。"""
    if not isinstance(data, dict):
        return "episode.json 的内容应该是一个对象（{...}）"
    for key in ("voice", "rate", "imageStyle", "visual", "prompt", "posterTitle", "titleStyle", "negativePrompt"):
        if key in data and not isinstance(data[key], str):
            return f"episode.json 的 {key} 必须是文字"
    if data.get("voice") and not VOICE_RE.fullmatch(data["voice"]):
        return f"音色的格式不对，例如 {DEFAULT_VOICE}"
    if data.get("rate") and not RATE_RE.fullmatch(data["rate"]):
        return "语速的格式不对，例如 -10%"
    if len(clean_poster_title(data)) > MAX_POSTER_TITLE:
        return f"posterTitle（画进图里的海报标题）最多 {MAX_POSTER_TITLE} 个字，太长容易写错"
    if re.search(r"[\"“”「」]", clean_poster_title(data)):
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


def clean_poster_title(data: dict) -> str:
    return "".join(str(data.get("posterTitle") or "").split())
