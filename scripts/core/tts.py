"""配音：edge-tts 按句合成并缓存在 .cache/tts，读音替换，裁掉每句首尾的静音。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import subprocess
import sys
from array import array
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import edge_tts

from .cli import report_progress
from .fsutil import write_text
from .project import ROOT

CACHE_DIR = ROOT / ".cache" / "tts"
SAMPLE_RATE = 24000
CLIP_CACHE_VERSION = 1  # 改了 trim_silence 的裁剪规则就加一，让缓存里每句配音的时长重新计算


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
                report_progress("合成配音", progress[0], progress[1])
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
        write_text(meta, json.dumps(data, ensure_ascii=False))
    return trimmed["samples"], trimmed["words"]


def clip_infos(tts_texts: list[str], voice: str, rate: str) -> dict[str, tuple[int, list]]:
    """批量取 clip_info，还没解码过的几句并行解码。"""
    uniq = list(dict.fromkeys(tts_texts))
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(uniq, pool.map(lambda t: clip_info(t, voice, rate), uniq)))
