"""各集的状态和详情（首页列表、视频页），以及网页上新建、保存文案和设置。"""
from __future__ import annotations

import bisect
import contextlib
import json
import os
import re
import tempfile
import threading
from pathlib import Path
from urllib.parse import quote

from core.cli import UserError
from core.episode_json import DEFAULT_RATE, DEFAULT_VOICE, episode_problem, is_prepared, load_episode, new_episode
from core.fsutil import write_text
from core.image_files import find_image
from core.project import (ASSET_DIR, AUDIO_FILE, COVERS, EPISODE_FILE, EPISODE_RE, EPISODES_DIR, IMAGE_EXTS,
                          IMAGE_STEM, OUT_DIR, ROOT, SCRIPTS_DIR)
from core.script_text import find_script, parse_script, script_matches, titles_from_filename

from .errors import HttpError
from .jobs import jobs

# 标题会写进文案的文件名：把文件名里不能用的符号换成全角
FILENAME_SAFE = str.maketrans({"\\": "＼", "/": "／", ":": "：", "*": "＊", "?": "？", '"': "＂", "<": "《", ">": "》", "|": "｜"})


def episode_dir(ep: str) -> Path:
    return EPISODES_DIR / ep


def file_stats(folder: Path) -> dict[str, tuple[int, int]]:
    """文件夹里每个文件的 (修改时间, 大小)。Windows 上列文件夹时顺带就读到了，不用逐个文件去查。"""
    stats: dict[str, tuple[int, int]] = {}
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                try:
                    if entry.is_file():
                        st = entry.stat()
                        stats[entry.name] = (st.st_mtime_ns, st.st_size)
                except OSError:  # 列出来以后被删掉了
                    continue
    except OSError:  # 文件夹不存在
        pass
    return stats


class Scripts:
    """texts/（和旧位置项目根目录）里的文案。列一次文件夹就能查所有集，不用每一集都扫一遍。"""

    def __init__(self) -> None:
        self.folders: list[tuple[Path, list[tuple[str, str]]]] = []
        for folder in (SCRIPTS_DIR, ROOT):
            names = [(os.path.normcase(name), name) for name in file_stats(folder)]
            self.folders.append((folder, sorted(n for n in names if n[0].endswith(".md"))))

    def ids(self) -> set[str]:
        """以数字开头的文案的集数。"""
        return {m.group(0) for _, names in self.folders for _, name in names if (m := re.match(r"\d+", name))}

    def find(self, ep: str) -> Path | None:
        """和 find_script 一样：先找 texts/，按边界规则匹配集数，避免 01 误命中 010.xxx.md。"""
        key = os.path.normcase(ep)
        for folder, names in self.folders:
            i = bisect.bisect_left(names, (key,))
            while i < len(names) and names[i][0].startswith(key):
                if script_matches(names[i][1], ep):
                    return folder / names[i][1]
                i += 1
        return None


def episode_ids() -> list[str]:
    """texts/（和旧位置项目根目录）里以数字开头的文案，加上已经有 episode.json 的集。"""
    ids = Scripts().ids()
    if EPISODES_DIR.is_dir():
        for d in EPISODES_DIR.iterdir():
            if EPISODE_RE.fullmatch(d.name) and (d / EPISODE_FILE).is_file():
                ids.add(d.name)
    return sorted(ids)


def next_episode_id() -> str:
    def taken(ep: str) -> bool:
        return (episode_dir(ep).exists() or (OUT_DIR / f"{ep}.mp4").exists()
                or any(next(folder.glob(f"{ep}*.md"), None) for folder in (SCRIPTS_DIR, ROOT)))

    n = max((int(ep) for ep in episode_ids() if ep.isdigit()), default=0) + 1
    while taken(f"{n:03d}"):
        n += 1
    return f"{n:03d}"


def check_episode(ep: str) -> None:
    if not EPISODE_RE.fullmatch(ep) or not ((episode_dir(ep) / EPISODE_FILE).is_file() or ep in Scripts().ids()):
        raise HttpError(404, f"找不到第 {ep} 集")


def load_episode_settings(ep: str) -> tuple[dict | None, str]:
    """这一集的 episode.json 原始内容：(内容, 读不出来的原因)，没有这个文件时两个都是空的。
    各项的格式不在这里检查：格式不对时网页上还要能打开、修改它。"""
    path = episode_dir(ep) / EPISODE_FILE
    if not path.exists():
        return None, ""
    try:
        return load_episode(path), ""
    except UserError as err:
        return None, str(err)


def public_url(rel: str) -> str:
    """public/ 里的文件的网址，带上修改时间作版本号：文件改了网址就变，浏览器不会用旧的缓存。"""
    try:
        version = (ASSET_DIR / rel).stat().st_mtime_ns
    except OSError:
        version = 0
    return f"/{quote(rel)}?v={version}"


def out_file(name: str, outs: dict[str, tuple[int, int]]) -> dict | None:
    if name not in outs:
        return None
    mtime_ns, size = outs[name]
    return {"name": name, "url": f"/out/{quote(name)}?v={mtime_ns}", "size": size, "mtime": mtime_ns / 1e9}


def image_names(files: dict[str, tuple[int, int]]) -> list[str]:
    names = {f"{IMAGE_STEM}{ext}" for ext in IMAGE_EXTS}
    return [n for n in files if n.lower() in names]


COVER_SUFFIXES = tuple(f"-{c['id']}" for c in COVERS)


def out_names(ep: str) -> list[str]:
    """out/ 里属于这一集的文件：视频、纯音频和三张封面。"""
    return [f"{ep}.mp4", f"{ep}.m4a", *(f"{ep}{s}.jpg" for s in COVER_SUFFIXES)]


def read_summary(ep: str, script: Path | None, files: dict, outs: dict) -> dict:
    ep_dir = episode_dir(ep)
    title, subtitle = titles_from_filename(script) if script else (f"第 {ep} 集", "")
    data, error = load_episode_settings(ep)
    prepared = bool(data and is_prepared(data))
    has_image = bool(image_names(files))
    duration = None
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        timeline = json.loads((ep_dir / "timeline.json").read_text(encoding="utf-8"))
        if timeline.get("version") == 2:
            duration = float(timeline["duration"])
    video = out_file(f"{ep}.mp4", outs)
    if video:
        # 成片之后又改过配音、字幕、标题或画面，就不是最新的了（这几个文件内容没变时不会重写）
        changed = [files[n][0] for n in ("timeline.json", AUDIO_FILE, *image_names(files)) if n in files]
        video["stale"] = max(changed, default=0) > outs[video["name"]][0]
    if not data or not (prepared or has_image):
        stage = "script"
    elif not has_image:
        stage = "image"
    elif not video or video["stale"]:
        stage = "ready"
    else:
        stage = "done"
    return {
        "id": ep, "title": title, "subtitle": subtitle, "stage": stage, "hasScript": bool(script),
        "hasEpisode": bool(data), "episodeError": error, "prepared": prepared, "hasImage": has_image,
        "duration": duration, "video": video, "audio": out_file(f"{ep}.m4a", outs),
        "covers": [c for c in (out_file(f"{ep}{s}.jpg", outs) for s in COVER_SUFFIXES) if c],
    }


# 各集的状态，按相关文件的修改时间和大小缓存：文件没变就不用重新读 episode.json、时间线，几百集也能很快列出来
SUMMARY_LOCK = threading.Lock()
summary_cache: dict[str, tuple[tuple, dict]] = {}


def summary(ep: str, scripts: Scripts | None = None, outs: dict | None = None, files: dict | None = None) -> dict:
    """一集的标题、进度和成片情况。列出所有集时由调用的地方传入已经列好的文件夹内容。"""
    scripts = scripts or Scripts()
    outs = file_stats(OUT_DIR) if outs is None else outs
    files = file_stats(episode_dir(ep)) if files is None else files
    script = scripts.find(ep)
    key = (script, tuple(sorted(files.items())), tuple(outs.get(n) for n in out_names(ep)))
    with SUMMARY_LOCK:
        cached = summary_cache.get(ep)
    if cached and cached[0] == key:
        data = cached[1]
    else:
        data = read_summary(ep, script, files, outs)
        with SUMMARY_LOCK:
            summary_cache[ep] = (key, data)
    job = jobs.latest(ep)
    return {**data, "job": jobs.public(job) if job else None}


def episode_summaries() -> list[dict]:
    """所有集的状态。texts/、out/ 和各集文件夹都只列一遍。"""
    scripts = Scripts()
    outs = file_stats(OUT_DIR)
    ids = scripts.ids()
    listed: dict[str, dict] = {}
    try:
        with os.scandir(EPISODES_DIR) as entries:
            for d in entries:
                if EPISODE_RE.fullmatch(d.name) and d.is_dir():
                    listed[d.name] = file_stats(Path(d.path))
                    if EPISODE_FILE in listed[d.name]:
                        ids.add(d.name)
    except OSError:  # 还没有任何一集
        pass
    with SUMMARY_LOCK:
        for ep in set(summary_cache) - ids:
            del summary_cache[ep]
    return [summary(ep, scripts, outs, listed.get(ep, {})) for ep in sorted(ids)]


def detail(ep: str) -> dict:
    check_episode(ep)
    data = summary(ep)
    script = find_script(ep, None)
    data["script"] = ({"name": script.name, "text": script.read_text(encoding="utf-8-sig")}
                      if script and script.is_file() else None)
    episode, _ = load_episode_settings(ep)
    data["episode"] = episode
    image = find_image(ep)
    data["image"] = public_url(image) if image else None
    timeline, version = None, None
    tl_path = episode_dir(ep) / "timeline.json"
    with contextlib.suppress(OSError, ValueError):
        timeline = json.loads(tl_path.read_text(encoding="utf-8"))
        version = str(tl_path.stat().st_mtime_ns)
    if isinstance(timeline, dict) and timeline.get("version") == 2:
        for key in ("audio", "image"):
            if timeline.get(key):
                timeline[key] = public_url(timeline[key])
    else:
        timeline = None
    data.update(timeline=timeline, timelineVersion=version)
    return data


def clean_title(value, name: str, required: bool) -> str:
    raw = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value or ""))
    text = " ".join(raw.split()).translate(FILENAME_SAFE).replace("——", "—").strip(" .")
    if required and not text:
        raise HttpError(400, f"请填写{name}")
    if len(text) > 60:
        raise HttpError(400, f"{name}太长了（最多 60 个字）")
    return text


def write_script(ep: str, body: dict, old: Path | None) -> None:
    """文案存为 texts/<集数>.标题——副标题.md，和手动放文案的规则一样。"""
    title = clean_title(body.get("title"), "标题", True)
    subtitle = clean_title(body.get("subtitle"), "副标题", False)
    # 统一成 \n：write_text 在 Windows 上会把 \n 写成 \r\n，原样写入 \r\n 会变成 \r\r\n，读出来行距翻倍
    text = str(body.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise HttpError(400, "请填写文案")
    if len(text) > 200_000:
        raise HttpError(400, "文案太长了")
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "script.md"
        probe.write_text(text, encoding="utf-8")
        if not any(u["kind"] == "line" for u in parse_script(probe)):
            raise HttpError(400, "文案里没有读到正文（标题、分隔线、网址这些不会读出来），请检查一下")
    SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    path = SCRIPTS_DIR / f"{ep}.{title}{'——' + subtitle if subtitle else ''}.md"
    write_text(path, text if text.endswith("\n") else text + "\n")
    if old and old.exists() and not old.samefile(path):
        old.unlink()


def validate_episode(data) -> None:
    """网页上保存的 episode.json：和命令行按同一套规则检查（episode_problem）。"""
    problem = episode_problem(data)
    if problem:
        raise HttpError(400, problem)


def episode_from_options(opts) -> dict:
    """新建视频时选的音色、语速和氛围声 → episode.json 的初始内容。"""
    if not isinstance(opts, dict):
        raise HttpError(400, "选项的格式不对")
    data = new_episode(str(opts.get("voice") or DEFAULT_VOICE), str(opts.get("rate") or DEFAULT_RATE))
    if "ambience" in opts:
        data["ambience"] = opts["ambience"]
    validate_episode(data)
    return data
