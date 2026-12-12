# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2"]
# ///
"""导出视频、音频和封面。

    npm run render -- 001                            导出 out/001.mp4、out/001.m4a 和 9:16 封面
    npm run render -- 001 --output out/001-v2.mp4    指定视频保存位置（音频、封面放在同一个文件夹，名字跟着变）

画面是静止的，所以不逐帧渲染：先用 Remotion 渲染一张背景（画面 + 压暗 + 标题，样式在 src/Backdrop.tsx）和一张 9:16 封面
（带完整标题，样式在 src/Cover.tsx），再用 ffmpeg 把背景、字幕（captions.ass）和音频（audio.m4a）合成 MP4，第一帧换成封面。
20 分钟的视频一两分钟就能导出。导出前会先更新配音和时间线（没改动时几秒就好）。

Remotion 只打包视频模板和这一集用到的图片（同一个磁盘上用硬链接，不占空间），用完就删。
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_episode import build  # noqa: E402
from core.cli import clock, report_progress, run_cli, UserError  # noqa: E402
from core.fsutil import atomic_output  # noqa: E402
from core.project import (  # noqa: E402
    ASSET_DIR, AUDIO_FILE, check_episode_id, COVERS, EPISODES_DIR, FPS, OUT_DIR, rel, REMOTION_CLI, ROOT, SIZE,
)
from core.registry import register  # noqa: E402

if TYPE_CHECKING:
    from typing import Self

WORK_DIR = ROOT / ".cache" / "render"
STALE_HOURS = 6  # 这么久以前的打包是中途被取消的导出留下的
CAPTION_FONT_FILE = ROOT / "public" / "fonts" / "NotoSansSC-Bold.otf"
CRF = "23"  # 画面静止，CRF 23 看不出和更高画质的差别，文件小很多


def node_or_die() -> str:
    node = shutil.which("node")
    if not node:
        raise UserError("没有找到 Node.js，请先安装（winget install OpenJS.NodeJS.LTS），装完重新打开终端")
    if not REMOTION_CLI.exists():
        raise UserError("还没有安装依赖：请先在项目文件夹里运行 npm install")
    return node


def read_timeline(episode: str) -> dict:
    path = EPISODES_DIR / episode / "timeline.json"
    if not path.is_file():
        raise UserError(f"第 {episode} 集还没有时间线：请先运行 npm run voice -- {episode}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise UserError(f"{rel(path)} 格式有误：{err}。重新运行 npm run voice -- {episode} 生成")
    if data.get("version") != 2:
        raise UserError(f"{rel(path)} 是旧版本的时间线，先运行 npm run voice -- {episode} 重新生成")
    return data


def used_files(episode: str, timeline: dict) -> list[str]:
    """渲染背景和封面时要读的文件（相对 public/ 的路径）：时间线和画面图片。"""
    paths = {f"episodes/{episode}/timeline.json", timeline.get("image")}
    # 只要 public/ 里面的相对路径，不让手改坏的时间线把别处的文件带进来
    return sorted(p for p in paths if isinstance(p, str) and re.fullmatch(r"[^:\\]+", p)
                  and not p.startswith("/") and ".." not in p.split("/"))


def place(src: Path, dest: Path) -> None:
    """把一个文件放进临时文件夹：能建硬链接就建（不占空间），建不了（不在同一个磁盘等）才复制。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dest)
    except OSError:
        shutil.copyfile(src, dest)


def clean_stale() -> None:
    """删掉中途被取消的导出留下的临时文件夹。里面只有普通文件和硬链接，删掉不影响原文件。"""
    cutoff = time.time() - STALE_HOURS * 3600
    with contextlib.suppress(OSError):
        for folder in WORK_DIR.iterdir():
            with contextlib.suppress(OSError):
                if folder.is_dir() and folder.stat().st_mtime < cutoff:
                    shutil.rmtree(folder, ignore_errors=True)


def run_quietly(cmd: list[str], cwd: Path = ROOT) -> bool:
    """运行命令但不打印它的输出，失败时才打印最后一段。"""
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                            check=False)
    if result.returncode != 0:
        print((result.stdout + result.stderr).strip()[-3000:], file=sys.stderr)
    return result.returncode == 0


class Bundle:
    """只放了一集文件的视频模板打包，渲染背景和封面都用它。用 with 包起来，用完自动删掉。"""

    def __init__(self, episode: str, node: str | None = None) -> None:
        self.episode = episode
        self.node = node or node_or_die()
        self.timeline = read_timeline(episode)
        self.work: Path | None = None
        self.dir = Path()

    def __enter__(self) -> Self:
        WORK_DIR.mkdir(parents=True, exist_ok=True)
        clean_stale()
        register(self.episode, str(self.timeline.get("title") or ""))
        self.work = Path(tempfile.mkdtemp(prefix=f"{self.episode}-", dir=WORK_DIR))
        try:
            self.dir = self._bundle()
            for asset in used_files(self.episode, self.timeline):
                if (ASSET_DIR / asset).is_file():
                    place(ASSET_DIR / asset, self.dir / "public" / asset)
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc) -> None:
        if self.work:
            shutil.rmtree(self.work, ignore_errors=True)
            self.work = None

    def _bundle(self) -> Path:
        assert self.work is not None
        out = self.work / "bundle"
        print("正在打包视频模板…", flush=True)
        started = time.time()
        # public 文件夹指定成一个不存在的位置，Remotion 就什么都不复制；这一集的文件接下来自己放进去
        if not run_quietly([self.node, str(REMOTION_CLI), "bundle", "src/index.ts",
                            f"--public-dir={self.work / 'public'}", f"--out-dir={out}"]) \
                or not (out / "index.html").is_file():
            raise UserError("打包视频模板失败，请查看上面的报错信息")
        print(f"打包完成，用时 {time.time() - started:.0f} 秒", flush=True)
        return out

    def still(self, name: str, output: Path) -> bool:
        """渲染一张图，name 是 backdrop（视频背景）或封面的 id（config/defaults.json 的 covers）。"""
        output.parent.mkdir(parents=True, exist_ok=True)
        quality = ["--jpeg-quality=92"] if output.suffix.lower() in (".jpg", ".jpeg") else []
        ok = run_quietly([self.node, str(REMOTION_CLI), "still", str(self.dir), f"ep{self.episode}-{name}",
                          str(output), *quality])
        return ok and output.exists()

    def covers(self, stem: Path) -> list[Path]:
        """封面：<stem>-<id>.jpg，id 和尺寸见 config/defaults.json 的 covers，第一张是 9:16 主封面。先写临时文件，成功了才替换。"""
        if not self.timeline.get("image"):
            print("注意：还没有画面，封面只有标题和纯色背景")
        done = []
        for cover in COVERS:
            name = cover["id"]
            final = stem.with_name(f"{stem.name}-{name}.jpg")
            print(f"正在生成封面 {rel(final)}…", flush=True)
            with atomic_output(final) as tmp:
                if not self.still(name, tmp):
                    raise UserError("生成封面失败，请查看上面的报错信息")
            done.append(final)
        return done


def encode(episode: str, timeline: dict, backdrop: Path, cover: Path, output: Path) -> None:
    """背景图 + 字幕 + 音频 → MP4，第一帧换成 9:16 封面（平台默认取第一帧当封面时就是它）。
    ffmpeg 在临时文件夹里运行，字幕和字体都用相对路径（Windows 盘符的冒号写进滤镜要转义）。"""
    ep_dir = EPISODES_DIR / episode
    duration = float(timeline["duration"])
    fade = float(timeline.get("fadeOut") or 0)
    work = backdrop.parent
    shutil.copyfile(ep_dir / "captions.ass", work / "captions.ass")
    shutil.copyfile(cover, work / "cover.jpg")
    place(CAPTION_FONT_FILE, work / "fonts" / CAPTION_FONT_FILE.name)
    fade_out = f",fade=t=out:st={duration - fade:.3f}:d={fade:.3f}" if fade > 0 else ""
    # 背景只有一帧：先转成 YUV 再循环，比每帧都解码、转换一遍快很多。封面只盖在第 0 帧上，总时长和字幕时间都不变
    graph = (f"[0:v]format=yuv420p,loop=loop=-1:size=1:start=0,setpts=N/{FPS}/TB,"
             f"ass=captions.ass:fontsdir=fonts[bg];"
             f"[1:v]scale={SIZE[0]}:{SIZE[1]},format=yuv420p[cv];"
             f"[bg][cv]overlay=enable='eq(n\\,0)'{fade_out}[v]")
    print(f"正在编码 {rel(output)}（{clock(duration)}）…", flush=True)
    started = last = time.time()
    with atomic_output(output) as tmp:
        cmd = ["ffmpeg", "-v", "error", "-y", "-nostats", "-progress", "pipe:1",
               "-framerate", str(FPS), "-i", backdrop.name, "-i", "cover.jpg", "-i", str(ep_dir / AUDIO_FILE),
               "-filter_complex", graph, "-map", "[v]", "-map", "2:a", "-t", f"{duration:.3f}", "-r", str(FPS),
               "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", CRF, "-g", str(FPS * 10),
               "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(tmp)]
        proc = subprocess.Popen(cmd, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace")
        assert proc.stdout is not None and proc.stderr is not None
        percent = 0
        for line in proc.stdout:
            m = re.match(r"out_time_us=(\d+)", line)
            if not m:
                continue
            now = min(99, int(int(m.group(1)) / 1e6 / max(duration, 1) * 100))
            if now != percent:
                percent = now
                report_progress("编码视频", percent, 100)
            if time.time() - last >= 3:
                last = time.time()
                print(f"编码进度 {percent}%", flush=True)
        err = proc.stderr.read()
        if proc.wait() != 0 or not tmp.exists():
            if "No such filter: 'ass'" in err:
                raise UserError("这个 ffmpeg 没有字幕组件（libass），没法把字幕烧进画面。请换成完整版："
                                   "Windows 用 winget install Gyan.FFmpeg，Mac 用 brew install ffmpeg")
            raise UserError(f"编码视频失败：{err.strip()[-1500:]}")
    print(f"编码完成，用时 {time.time() - started:.0f} 秒", flush=True)


def export(episode: str, output: Path | None = None, node: str | None = None, script: str | None = None) -> dict:
    """更新时间线 → 渲染背景和封面 → 合成视频 → 复制音频。script 是手动指定的文案路径。返回各个文件的路径。"""
    node = node or node_or_die()
    build(episode, script=script, verbose=False)
    timeline = read_timeline(episode)
    if not timeline.get("image"):
        raise UserError(f"还没有画面：先出图（npm run image -- {episode}），或者自己画好竖图存成 "
                           f"{rel(EPISODES_DIR / episode / 'image.jpg')}")
    output = output or OUT_DIR / f"{episode}.mp4"
    output.parent.mkdir(parents=True, exist_ok=True)
    stem = output.with_suffix("")
    with Bundle(episode, node) as bundle:
        assert bundle.work is not None
        backdrop = bundle.work / "backdrop.png"
        print("正在渲染视频背景…", flush=True)
        if not bundle.still("backdrop", backdrop):
            raise UserError("渲染视频背景失败，请查看上面的报错信息")
        covers = bundle.covers(stem)
        encode(episode, timeline, backdrop, covers[0], output)
    audio = output.with_suffix(".m4a")
    with atomic_output(audio) as tmp:
        shutil.copyfile(EPISODES_DIR / episode / AUDIO_FILE, tmp)
    return {"video": output, "audio": audio, "covers": covers, "duration": float(timeline["duration"])}


def main() -> None:
    parser = argparse.ArgumentParser(description="导出视频、音频和封面")
    parser.add_argument("episode", help="集数编号，例如 001")
    parser.add_argument("--output", help="视频保存位置（.mp4），默认 out/<集数>.mp4")
    args = parser.parse_args()
    check_episode_id(args.episode)
    output = Path(os.path.abspath(args.output)) if args.output else None
    if output and output.suffix.lower() != ".mp4":
        raise UserError("视频只能保存为 .mp4")
    result = export(args.episode, output)
    print(f"已导出：{rel(result['video'])}、{rel(result['audio'])}（纯音频）、"
          f"封面 {'、'.join(p.name for p in result['covers'])}")


if __name__ == "__main__":
    run_cli(main)
