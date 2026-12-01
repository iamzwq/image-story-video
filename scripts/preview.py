# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2", "pypinyin>=0.55"]
# ///
"""预览：打开 Remotion Studio，左侧选 ep001 这样的集数、按空格播放，ep001-cover 是封面；改了文件刷新浏览器即可。

    npm run dev
    npm run dev -- --port=3001        默认端口被占用时换一个

各集的素材在数据目录的 public/ 里（.env 里设置了 DATA_DIR 时在那个文件夹里），这里把它交给 Remotion。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_episode as be  # noqa: E402
import render as rd  # noqa: E402


def main() -> None:
    node = rd.node_or_die()
    be.sync_registry()
    args = sys.argv[1:]
    if not any(a == "--public-dir" or a.startswith("--public-dir=") for a in args):
        be.ASSET_DIR.mkdir(parents=True, exist_ok=True)
        args.insert(0, f"--public-dir={be.ASSET_DIR}")
    try:
        code = subprocess.call([node, str(rd.REMOTION_CLI), "studio", *args], cwd=be.ROOT)
    except KeyboardInterrupt:
        code = 130
    sys.exit(code)


if __name__ == "__main__":
    main()
