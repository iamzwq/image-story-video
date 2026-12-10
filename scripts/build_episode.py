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
import hashlib
import json
import shutil
from dataclasses import dataclass

from core.cli import UserError, clock, run_cli
from core.episode_json import DEFAULT_RATE, DEFAULT_VOICE, Episode, new_episode, read_episode
from core.fsutil import write_if_changed, write_json
from core.image_files import find_image, image_title, probe_size
from core.project import ASSET_DIR, AUDIO_FILE, EPISODE_FILE, EPISODES_DIR, FPS, SIZE, check_episode_id, rel
from core.registry import register
from core.script_text import chapter_label, find_script, missing_script, script_pieces, titles_from_filename
from core.sound import (MIX_VERSION, NARRATION_CACHE, TARGET_LUFS, TRUE_PEAK, mix_audio, narration_current,
                        normalize_loudness, write_narration, write_stamp)
from core.subtitles import ass_text, finalize_captions, line_captions, srt_text
from core.tts import SAMPLE_RATE, apply_pronunciation, clip_infos, synth_all

FADE_OUT = 1.5  # 讲完以后画面和声音淡出的秒数（不超过结尾停顿，不会盖住人声）


@dataclass
class Layout:
    """排好的时间线（秒）。plan 是整条人声怎么拼：数字是静音的采样数，文字是一句配音（按读音替换后的文字）。"""
    plan: list[int | str]
    captions: list[dict]
    chapters: list[dict]
    speech: float  # 讲完的时刻
    total: float  # 加上结尾停顿的总时长


def layout(pieces: list[tuple[dict, list[str]]], narr: dict[str, tuple[str, list[int]]],
           clips: dict[str, tuple[int, list]], pauses: dict[str, float]) -> Layout:
    """按文案单元、每句配音的长度和停顿设置排出时间线，只计算、不读写文件。
    narr：显示文字 → (朗读文字, 下标映射)；clips：朗读文字 → (采样数, 逐词时间)。"""
    plan: list[int | str] = []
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
    return Layout(plan, finalize_captions(captions), chapters, speech, now())


def update_audio(episode: str, ep: Episode, tl: Layout, fade: float) -> None:
    """按时间线拼人声、统一响度、混上氛围声，写出 audio.m4a。人声和混音分别记下是按什么做的，没改动就沿用上次的。"""
    audio = EPISODES_DIR / episode / AUDIO_FILE
    narration = NARRATION_CACHE / f"{episode}.wav"
    narr_stamp = NARRATION_CACHE / f"{episode}.json"
    audio_stamp = NARRATION_CACHE / f"{episode}.audio.json"
    narr_key = hashlib.sha1(json.dumps([SAMPLE_RATE, TARGET_LUFS, TRUE_PEAK, ep.voice, ep.rate, tl.plan],
                                       ensure_ascii=False).encode("utf-8")).hexdigest()
    audio_key = hashlib.sha1(json.dumps([MIX_VERSION, narr_key, ep.ambience, round(tl.total, 3), round(fade, 3)])
                             .encode("utf-8")).hexdigest()
    if narration_current(audio, audio_stamp, audio_key):
        print("配音和氛围声都没有改动，沿用上次的 audio.m4a")
        return
    if narration_current(narration, narr_stamp, narr_key):
        print("人声没有改动，只重新混合氛围声")
    else:
        NARRATION_CACHE.mkdir(parents=True, exist_ok=True)
        write_narration(narration, tl.plan, ep.voice, ep.rate)
        loudness = normalize_loudness(narration)
        if loudness is not None:
            print(f"人声响度：{loudness[0]:.1f} LUFS → {loudness[1]:.1f} LUFS")
        write_stamp(narration, narr_stamp, narr_key)
    print(f"正在生成音频（{clock(tl.total)}）…", flush=True)
    mix_audio(narration, audio, ep.ambience, tl.total, fade)
    write_stamp(audio, audio_stamp, audio_key)


def warn_image_size(image: str) -> None:
    """画面图片不是 9:16 或者分辨率太低时提醒一下。"""
    size = probe_size(ASSET_DIR / image)
    if not size:
        return
    width, height = SIZE
    if abs((size[0] / size[1]) / (width / height) - 1) > 0.15:
        print(f"注意：画面图片是 {size[0]}x{size[1]}，不是 9:16 竖图，会被裁掉一部分")
    elif min(size) < 0.6 * min(width, height):
        print(f"注意：画面图片只有 {size[0]}x{size[1]}，分辨率偏低，画面可能发糊")


def build(episode: str, *, script: str | None = None, voice: str | None = None, rate: str | None = None,
          verbose: bool = True) -> dict:
    """生成配音（可加氛围声）、字幕和时间线。script 是手动指定的文案路径；
    voice、rate 只在还没有 episode.json、要新建它的时候用。"""
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise UserError("没有找到 ffmpeg，请先安装（例如 winget install Gyan.FFmpeg）")
    ep_dir = EPISODES_DIR / episode
    path = ep_dir / EPISODE_FILE
    md_path = find_script(episode, script)
    if md_path is None or not md_path.exists():
        raise UserError(missing_script(episode))
    if not path.exists():
        ep_dir.mkdir(parents=True, exist_ok=True)
        write_json(path, new_episode(voice, rate))
        print(f"已按默认设置新建 {rel(path)}（画面提示词是空的，可以运行 npm run ai -- {episode} 让大模型来写）")
    ep = read_episode(path)
    title, subtitle = titles_from_filename(md_path)

    pieces = script_pieces(md_path)
    narr = {t: apply_pronunciation(t, ep.pronunciation) for _, texts in pieces for t in texts}
    tts_texts = [v[0] for v in narr.values()]
    synth_all(tts_texts, ep.voice, ep.rate)
    # 先只排时间线，真正拼接配音留到有改动时
    tl = layout(pieces, narr, clip_infos(tts_texts, ep.voice, ep.rate), ep.pauses)
    fade = min(ep.pauses["end"], FADE_OUT)
    update_audio(episode, ep, tl, fade)

    image = find_image(episode)
    timeline = {
        "version": 2, "episode": episode, "title": title, "subtitle": subtitle,
        "width": SIZE[0], "height": SIZE[1], "fps": FPS, "duration": round(tl.total, 3), "fadeOut": round(fade, 3),
        "audio": f"episodes/{episode}/{AUDIO_FILE}", "image": image, "titleInImage": bool(image_title(episode, image)),
        "captions": tl.captions, "chapters": tl.chapters,
    }
    write_if_changed(ep_dir / "timeline.json", json.dumps(timeline, ensure_ascii=False, indent=2) + "\n")
    write_if_changed(ep_dir / "captions.srt", srt_text(tl.captions))
    write_if_changed(ep_dir / "captions.ass", ass_text(tl.captions))
    register(episode, title)

    if image:
        warn_image_size(image)
    print()
    print(f"总时长 {clock(tl.total)}（讲述约 {clock(tl.speech)}），"
          f"{len(tl.captions)} 条字幕" + (f"，{len(tl.chapters)} 个章节" if tl.chapters else "") + "，"
          + ("已有画面" if image else "还没有画面"))
    if verbose:
        print("已生成：audio.m4a、timeline.json、captions.srt、captions.ass")
        if not image:
            hint = "" if ep.prompt else f"（还没有画面提示词，先运行 npm run ai -- {episode}）"
            print(f"出图：npm run image -- {episode}{hint}，或者自己画好图存成 {rel(ep_dir / 'image.jpg')}")
        print(f"下一步：npm run dev 预览；满意后 npm run render -- {episode} 导出视频和封面")
    return {"image": bool(image), "duration": tl.total}


def main() -> None:
    parser = argparse.ArgumentParser(description="口播文案 → 配音（可加氛围声）+ 字幕 + 时间线")
    parser.add_argument("episode", help="集数编号，例如 001")
    parser.add_argument("--script", help="文案 .md 路径（默认自动找 texts/ 里以集数编号开头的 .md）")
    parser.add_argument("--voice", help=f"还没有 episode.json 时用的音色（默认 {DEFAULT_VOICE}）")
    parser.add_argument("--rate", help=f"还没有 episode.json 时用的语速，如 -10%%（默认 {DEFAULT_RATE.replace('%', '%%')}）")
    args = parser.parse_args()
    check_episode_id(args.episode)
    build(args.episode, script=args.script, voice=args.voice, rate=args.rate)


if __name__ == "__main__":
    run_cli(main)
