# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2"]
# ///
"""只生成封面：画面 + 标题，9:16、3:4、1:1 三种比例（样式在 src/Cover.tsx，npm run dev 里可以预览）。

    npm run cover -- 002                        输出 out/002-cover.jpg、out/002-cover-3x4.jpg、out/002-cover-1x1.jpg
    npm run cover -- 002 --output out/新封面     指定保存位置和文件名开头

导出视频时会顺带生成封面；改了标题或画面、只想更新封面时用这个命令。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_episode import build  # noqa: E402
from core.cli import run_cli  # noqa: E402
from core.project import check_episode_id, OUT_DIR, rel  # noqa: E402
import render as rd  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="生成封面：画面 + 标题，9:16、3:4、1:1 三种比例")
    parser.add_argument("episode", help="集数编号，例如 002")
    parser.add_argument("--output", help="保存位置和文件名开头，默认 out/<集数>（后面会加 -cover.jpg 等）")
    args = parser.parse_args()
    check_episode_id(args.episode)

    node = rd.node_or_die()
    build(args.episode, verbose=False)
    stem = Path(os.path.abspath(args.output)) if args.output else OUT_DIR / args.episode
    with rd.Bundle(args.episode, node) as bundle:
        covers = bundle.covers(stem)
    print(f"已生成封面：{'、'.join(rel(p) for p in covers)}")


if __name__ == "__main__":
    run_cli(main)
