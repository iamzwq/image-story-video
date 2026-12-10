"""整条音频：把各句配音拼成人声、统一响度，再混上氛围声；拼好的人声缓存在 .cache/narration。"""
from __future__ import annotations

import json
import math
import re
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .cli import UserError
from .fsutil import atomic_output, write_json
from .project import ROOT
from .tts import SAMPLE_RATE, load_tts

# 每集拼好的整条配音（只有人声，几十分钟的 wav 很大，所以不放在数据目录里）和它是按什么拼出来的
NARRATION_CACHE = ROOT / ".cache" / "narration"
MIX_VERSION = 1  # 改了 mix_audio 的混音方式就加一，让 audio.m4a 重新生成
TARGET_LUFS = -16.0  # 人声的响度目标，和常见短视频平台的音量差不多；双声道成片的响度和它一样
TRUE_PEAK = -3.0  # 给 AAC 编码的峰值过冲留余量，避免成片削波


def write_narration(path: Path, plan: list, voice: str, rate: str) -> None:
    """按拼接步骤写出整条配音：先写临时文件再原子替换，避免中途失败留下损坏文件。"""
    texts = list(dict.fromkeys(step for step in plan if isinstance(step, str)))
    with ThreadPoolExecutor(max_workers=8) as pool:
        audio = dict(zip(texts, pool.map(lambda t: load_tts(t, voice, rate)[0], texts)))
    with atomic_output(path) as tmp, wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        for step in plan:
            w.writeframes(b"\x00\x00" * step if isinstance(step, int) else audio[step])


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
    with atomic_output(path) as tmp:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(path), "-af",
             f"loudnorm=I={TARGET_LUFS}:TP={TRUE_PEAK}:LRA=11:measured_I={stats['input_i']}"
             f":measured_TP={stats['input_tp']}:measured_LRA={stats['input_lra']}"
             f":measured_thresh={stats['input_thresh']}:offset={stats['target_offset']}:linear=true",
             "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(tmp)],
            check=True,
        )
    after = measure_loudness(path)
    return float(stats["input_i"]), float(after["input_i"]) if after else TARGET_LUFS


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
        raise UserError(f"没能生成氛围声（ffmpeg 不支持 anoisesrc？）：{probe.stderr.strip()[-300:]}")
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
    with atomic_output(dest) as tmp:
        subprocess.run([*cmd, "-filter_complex", graph, "-map", "[a]", "-t", f"{total:.3f}", "-ac", "2", "-ar", "48000",
                        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(tmp)], check=True)


def write_stamp(path: Path, stamp: Path, key: str) -> None:
    stamp.parent.mkdir(parents=True, exist_ok=True)
    st = path.stat()
    write_json(stamp, {"key": key, "size": st.st_size, "mtime": st.st_mtime_ns})
