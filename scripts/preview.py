# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2"]
# ///
"""预览：打开 Remotion Studio，左侧选 ep001 这样的集数、按空格播放；ep001-backdrop 是视频背景，ep001-cover 等是封面。

    npm run dev
    npm run dev -- --port=3001        默认端口被占用时换一个

各集的素材在数据目录的 public/ 里（.env 里设置了 DATA_DIR 时在那个文件夹里），这里把它交给 Remotion。
导出不走 Remotion 的逐帧渲染（见 render.py），这里的预览和成片只在字幕的描边细节上略有差别。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core.cli import run_cli  # noqa: E402
from core.project import ASSET_DIR, REMOTION_CLI, ROOT  # noqa: E402
from core.registry import sync_registry  # noqa: E402
import render as rd  # noqa: E402


def main() -> None:
    node = rd.node_or_die()
    sync_registry()
    args = sys.argv[1:]
    if not any(a == "--public-dir" or a.startswith("--public-dir=") for a in args):
        ASSET_DIR.mkdir(parents=True, exist_ok=True)
        args.insert(0, f"--public-dir={ASSET_DIR}")
    try:
        code = subprocess.call([node, str(REMOTION_CLI), "studio", *args], cwd=ROOT)
    except KeyboardInterrupt:
        code = 130
    sys.exit(code)


if __name__ == "__main__":
    run_cli(main)
