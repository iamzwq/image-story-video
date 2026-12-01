# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2", "pypinyin>=0.55"]
# ///
"""生成视频封面：视频第一个画面 + 黑底白字的标题栏（样式在 src/Cover.tsx，npm run dev 里可以预览）。

    npm run cover -- 002                       输出 out/002-cover.jpg
    npm run cover -- 002 --output cover.jpg    指定保存位置（.jpg 或 .png）

封面直接用图片生成，不需要先导出视频；改了标题或第一张图后重新运行即可。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_episode as be  # noqa: E402
import render as rd  # noqa: E402


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="生成视频封面：第一个画面 + 黑底白字标题")
    parser.add_argument("episode", help="集数编号，例如 002")
    parser.add_argument("--output", help="封面保存位置（.jpg 或 .png），默认 out/<集数>-cover.jpg")
    args = parser.parse_args()

    node = rd.node_or_die()
    if not (be.EPISODES_DIR / args.episode / "timeline.json").exists():
        be.die(f"第 {args.episode} 集还没有时间线：请先运行 npm run voice -- {args.episode}")
    output = Path(os.path.abspath(args.output)) if args.output else be.OUT_DIR / f"{args.episode}-cover.jpg"
    if output.suffix.lower() not in (".jpg", ".jpeg", ".png"):
        be.die("封面只能保存为 .jpg 或 .png")
    with rd.Bundle(args.episode, node) as bundle:
        ok = bundle.cover(output)
    if not ok:
        be.die("生成封面失败，请查看上面的报错信息")
    print(f"已生成封面：{be.rel(output)}")


if __name__ == "__main__":
    main()
