# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2", "pypinyin>=0.55"]
# ///
"""用 Remotion 导出视频或某一帧的画面。

    npm run render -- 001                          导出 out/001.mp4（写成 ep001 也可以）
    npm run render -- 001 --cover                  导出视频后再生成封面 out/001-cover.jpg
    npm run render -- 001 out/001-v2.mp4           指定文件名
    npm run render -- 001 --frames=0-899           其余参数原样交给 remotion render，例如 --scale=0.5
    npm run still -- 001 out/frame.png --frame=60  导出第 2 秒的画面（ep001-cover 是封面）

集数要写在最前面。直接运行 npx remotion render 时，Remotion 会先把整个 public/ 文件夹（所有集的图片和配音）
复制一份，集数越多越慢，中途取消时复制的文件还会一直留在临时文件夹里。这里先单独打包视频模板，再只把这一集
用到的文件放进去：同一个磁盘上用硬链接（不占空间，删掉它也不影响原文件），不在同一个磁盘时才复制。
视频和封面共用一份打包，用完就删。
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_episode as be  # noqa: E402
from envfile import env, load_env  # noqa: E402

if TYPE_CHECKING:
    from typing import Self

REMOTION_CLI = be.ROOT / "node_modules" / "@remotion" / "cli" / "remotion-cli.js"
WORK_DIR = be.ROOT / ".cache" / "render"
STALE_HOURS = 6  # 这么久以前的打包是中途被取消的导出留下的
# 命令行里以这些扩展名结尾的参数是保存位置
OUTPUT_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".ts", ".gif", ".mp3", ".aac", ".m4a", ".wav",
                   ".png", ".jpg", ".jpeg", ".webp", ".pdf"}
CODEC_EXTS = {"h264": "mp4", "h265": "mp4", "vp8": "webm", "vp9": "webm", "prores": "mov", "gif": "gif",
              "h264-mkv": "mkv", "h264-ts": "ts", "mp3": "mp3", "aac": "aac", "wav": "wav"}
IMAGE_FORMAT_EXTS = {"png": "png", "jpeg": "jpg", "webp": "webp", "pdf": "pdf"}
# 导出视频的默认画质：Remotion 默认 CRF 18（约 9 Mbps），画面是缓慢移动的插画，CRF 23 看不出差别，
# 文件小一半以上（5 分钟约 130 MB）。命令行里自己写了 --crf 或 --video-bitrate 时不加
DEFAULT_CRF = "23"


def node_or_die() -> str:
    node = shutil.which("node")
    if not node:
        be.die("没有找到 Node.js，请先安装（winget install OpenJS.NodeJS.LTS），装完重新打开终端")
    if not REMOTION_CLI.exists():
        be.die("还没有安装依赖：请先在项目文件夹里运行 npm install")
    return node


def read_timeline(episode: str) -> dict:
    path = be.EPISODES_DIR / episode / "timeline.json"
    if not path.is_file():
        be.die(f"第 {episode} 集还没有时间线：请先运行 npm run voice -- {episode}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as err:
        be.die(f"{be.rel(path)} 格式有误：{err}。重新运行 npm run voice -- {episode} 生成")


def used_files(episode: str, timeline: dict) -> list[str]:
    """导出这一集时要读的文件（相对 public/ 的路径）：时间线本身，以及它用到的配音、背景音乐和图片。"""
    paths = {f"episodes/{episode}/timeline.json", timeline.get("audio")}
    paths |= {s.get("image") for s in timeline.get("scenes", []) if isinstance(s, dict)}
    if isinstance(timeline.get("bgm"), dict):
        paths.add(timeline["bgm"].get("src"))
    # 只要 public/ 里面的相对路径，不让手改坏的时间线把别处的文件带进来
    return sorted(p for p in paths if isinstance(p, str) and re.fullmatch(r"[^:\\]+", p)
                  and not p.startswith("/") and ".." not in p.split("/"))


def place(src: Path, dest: Path) -> int:
    """把一个文件放进打包，返回复制的字节数：能建硬链接就建（不占空间），建不了（不在同一个磁盘等）才复制。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dest)
        return 0
    except OSError:
        shutil.copyfile(src, dest)
        return dest.stat().st_size


def clean_stale() -> None:
    """删掉中途被取消的导出留下的打包。里面只有普通文件和硬链接，删掉不影响原文件。"""
    cutoff = time.time() - STALE_HOURS * 3600
    with contextlib.suppress(OSError):
        for folder in WORK_DIR.iterdir():
            with contextlib.suppress(OSError):
                if folder.is_dir() and folder.stat().st_mtime < cutoff:
                    shutil.rmtree(folder, ignore_errors=True)


def run_quietly(cmd: list[str]) -> bool:
    """运行命令但不打印它的输出，失败时才打印最后一段。"""
    result = subprocess.run(cmd, cwd=be.ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                            check=False)
    if result.returncode != 0:
        print((result.stdout + result.stderr).strip()[-3000:], file=sys.stderr)
    return result.returncode == 0


class Bundle:
    """只放了一集文件的视频模板打包，导出视频、封面都用它。用 with 包起来，用完自动删掉。"""

    def __init__(self, episode: str, node: str | None = None) -> None:
        self.episode = episode
        self.node = node or node_or_die()
        self.timeline = read_timeline(episode)
        self.work: Path | None = None
        self.dir = Path()

    def __enter__(self) -> Self:
        WORK_DIR.mkdir(parents=True, exist_ok=True)
        clean_stale()
        be.register(self.episode, str(self.timeline.get("title") or ""))
        self.work = Path(tempfile.mkdtemp(prefix=f"{self.episode}-", dir=WORK_DIR))
        try:
            self.dir = self._bundle()
            self._place_files()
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
            be.die("打包视频模板失败，请查看上面的报错信息")
        print(f"打包完成，用时 {time.time() - started:.0f} 秒", flush=True)
        return out

    def _place_files(self) -> None:
        public = self.dir / "public"
        copied = 0
        for rel in used_files(self.episode, self.timeline):
            src = be.ASSET_DIR / rel
            if src.is_file():
                copied += place(src, public / rel)
        if copied:
            print(f"复制了这一集的文件 {copied / 1024 / 1024:.0f} MB（数据目录和项目文件夹不在同一个磁盘时没法用硬链接）",
                  flush=True)

    def render(self, output: Path, extra: list[str] | tuple[str, ...] = ()) -> bool:
        """导出视频，Remotion 的进度直接打印出来。命令行未显式指定的项会读取 .env 里的 RENDER_* 默认配置。"""
        load_env(be.ROOT)
        output.parent.mkdir(parents=True, exist_ok=True)
        merged = resolve_render_flags(list(extra))
        result = subprocess.run([self.node, str(REMOTION_CLI), "render", str(self.dir), f"ep{self.episode}",
                                 str(output), *merged], cwd=be.ROOT, check=False)
        return result.returncode == 0 and output.exists()

    def still(self, composition: str, output: Path, extra: list[str] | tuple[str, ...] = (),
              quiet: bool = False) -> bool:
        """导出一帧画面，composition 是 ep<集数>（视频）或 ep<集数>-cover（封面）。"""
        output.parent.mkdir(parents=True, exist_ok=True)
        cmd = [self.node, str(REMOTION_CLI), "still", str(self.dir), composition, str(output), *extra]
        ok = run_quietly(cmd) if quiet else subprocess.run(cmd, cwd=be.ROOT, check=False).returncode == 0
        return ok and output.exists()

    def cover(self, output: Path) -> bool:
        """封面：视频第一个画面 + 黑底白字的标题栏（样式在 src/Cover.tsx）。"""
        images = [s for s in self.timeline.get("scenes", []) if s.get("type") == "image"]
        first = next((s for s in images if s.get("image")), None)
        if first is None:
            print("注意：还没有任何图片，封面只有标题和纯色背景")
        elif images[0] is not first:
            print(f"注意：{images[0]['id']} 还没有图片，封面背景暂时用了 {first['id']} 的图片")
        print(f"正在生成封面 {be.rel(output)}…", flush=True)
        quality = ["--jpeg-quality=92"] if output.suffix.lower() in (".jpg", ".jpeg") else []
        return self.still(f"ep{self.episode}-cover", output, quality, quiet=True)


# 互斥的渲染参数组：命令行传了其中任意一个，就忽略 .env 里的同组参数，避免冲突
CONFLICT_GROUPS = ({"crf", "video-bitrate"},)


def flag_name(arg: str) -> str | None:
    if not arg.startswith("--") or arg == "--":
        return None
    return arg[2:].split("=", 1)[0]


def has_flag(args: list[str], name: str) -> bool:
    return any(flag_name(a) == name for a in args)


def overridden_by_cli(cli_extra: list[str], name: str) -> bool:
    if has_flag(cli_extra, name):
        return True
    for group in CONFLICT_GROUPS:
        if name in group and any(has_flag(cli_extra, other) for other in group):
            return True
    return False


def split_env_args(raw: str) -> list[str]:
    """拆分 .env 里的 RENDER_EXTRA_ARGS：支持 --key="a b" 与 "a b"，Windows 下保留反斜杠路径。"""
    if os.name != "nt":
        return shlex.split(raw, posix=True)
    tokens: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    in_token = False
    for ch in raw:
        if quote:
            if ch == quote:
                quote = None
            else:
                buf.append(ch)
        elif ch in ("'", '"'):
            quote = ch
            in_token = True
        elif ch.isspace():
            if in_token:
                tokens.append("".join(buf))
                buf.clear()
                in_token = False
        else:
            buf.append(ch)
            in_token = True
    if quote:
        raise ValueError("引号没有成对闭合")
    if in_token:
        tokens.append("".join(buf))
    return tokens


def flag_value(args: list[str], name: str) -> str | None:
    for i, a in enumerate(args):
        if a == f"--{name}" and i + 1 < len(args):
            return args[i + 1]
        if a.startswith(f"--{name}="):
            return a.split("=", 1)[1]
    return None


def resolve_render_flags(cli_extra: list[str]) -> list[str]:
    """合并命令行参数与 .env 里的 RENDER_* 默认参数（命令行参数及同组互斥参数始终优先）。"""
    merged = list(cli_extra)
    raw_extra = env("RENDER_EXTRA_ARGS")
    if raw_extra:
        try:
            tokens = split_env_args(raw_extra)
        except ValueError as err:
            be.die(f".env 里的 RENDER_EXTRA_ARGS 格式有误：{err}")
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            name = flag_name(tok)
            if name and "=" not in tok and i + 1 < len(tokens) and not tokens[i + 1].startswith("-"):
                if not overridden_by_cli(cli_extra, name):
                    merged.extend((tok, tokens[i + 1]))
                i += 2
            else:
                if not (name and overridden_by_cli(cli_extra, name)):
                    merged.append(tok)
                i += 1
    concurrency = env("RENDER_CONCURRENCY")
    if concurrency and not has_flag(merged, "concurrency"):
        merged.append(f"--concurrency={concurrency}")
    codec = flag_value(merged, "codec") or "h264"
    preset = env("RENDER_X264_PRESET")
    if codec == "h264" and preset and not has_flag(merged, "x264-preset"):
        merged.append(f"--x264-preset={preset}")
    if codec in ("h264", "h265") and not any(has_flag(merged, f) for f in ("crf", "video-bitrate")):
        crf = env("RENDER_CRF") or DEFAULT_CRF
        merged.append(f"--crf={crf}")
    return merged


def parse_target(target: str, still: bool) -> tuple[str, str]:
    """命令行里写的 001、ep001（导出单帧时还可以是封面 ep001-cover）→ (集数, Remotion 里的名字)。"""
    candidates = []
    m = re.fullmatch(r"ep(.+?)(-cover)?", target)
    if m:
        candidates.append((m.group(1), target))
    candidates.append((target, f"ep{target}"))
    for episode, composition in candidates:
        if re.fullmatch(r"[A-Za-z0-9-]+", episode) and (be.EPISODES_DIR / episode / "timeline.json").is_file():
            if composition.endswith("-cover") and not still:
                be.die(f"封面请用 npm run cover -- {episode}，或者导出视频时加 --cover")
            return episode, composition
    be.die(f"找不到第 {target} 集的时间线（在 {be.rel(be.EPISODES_DIR)} 里）：先运行 npm run voice -- <集数>")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    args = sys.argv[1:]
    still, cover = "--still" in args, "--cover" in args
    args = [a for a in args if a not in ("--still", "--cover")]
    if not args or args[0] in ("-h", "--help") or args[0].startswith("-"):
        print(__doc__)
        sys.exit(0 if args and args[0] in ("-h", "--help") else 1)
    episode, composition = parse_target(args[0], still)
    rest = args[1:]
    output = None
    for i, a in enumerate(rest):
        if not a.startswith("-") and Path(a).suffix.lower() in OUTPUT_SUFFIXES:
            output = Path(os.path.abspath(rest.pop(i)))
            break
    node = node_or_die()

    if still:
        if output is None:
            fmt = flag_value(rest, "image-format") or "png"
            name = f"{episode}-cover" if composition.endswith("-cover") else episode
            output = be.OUT_DIR / f"{name}.{IMAGE_FORMAT_EXTS.get(fmt, fmt)}"
        with Bundle(episode, node) as bundle:
            ok = bundle.still(composition, output, rest)
        if not ok:
            be.die("导出画面失败，请查看上面的报错信息")
        print(f"已导出：{be.rel(output)}")
        return

    if output is None:
        output = be.OUT_DIR / f"{episode}.{CODEC_EXTS.get(flag_value(rest, 'codec') or 'h264', 'mp4')}"
    cover_path = output.with_name(f"{output.stem}-cover.jpg") if cover else None
    with Bundle(episode, node) as bundle:
        dur = float(bundle.timeline.get("duration") or 0)
        fps_val = int(bundle.timeline.get("fps") or 30)
        total_frames = max(1, math.ceil(dur * fps_val))
        print(f"正在导出 {be.rel(output)}（约 {dur / 60:.1f} 分钟，{fps_val} fps，共 {total_frames} 帧）…", flush=True)
        if not bundle.render(output, rest):
            be.die("导出视频失败，请查看上面的报错信息")
        if cover_path and not bundle.cover(cover_path):
            be.die("视频已经导出，但封面生成失败，请查看上面的报错信息")
    print(f"已导出：{be.rel(output)}" + (f"，封面：{be.rel(cover_path)}" if cover_path else ""))


if __name__ == "__main__":
    main()
