# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2", "pypinyin>=0.55"]
# ///
"""一键生成：文案 → AI 准备（读音、画面）→ 配音 → 出图 → 导出视频、音频和封面，中途不需要人工操作。

    npm run make -- 002                    用 texts/ 里 002 开头的文案做出 out/002.mp4、out/002.m4a 和封面
    npm run make -- 002 --provider ark     指定生图平台
    npm run make -- 002 --rate=-10%        还没准备过时用这个语速

已经完成的步骤会跳过（准备过了、已有画面），中途中断后重新运行即可接着做。
"""
from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_episode import build  # noqa: E402
from core.cli import clock, report_stage, run_cli, UserError  # noqa: E402
from core.episode_json import is_prepared, load_episode  # noqa: E402
from core.image_files import find_image  # noqa: E402
from core.project import check_episode_id, EPISODE_FILE, EPISODES_DIR, rel, ROOT  # noqa: E402
from core.script_text import find_script, missing_script  # noqa: E402
import gen_image as gi  # noqa: E402
import prepare as pp  # noqa: E402
import render as rd  # noqa: E402
from core.api_common import llm_settings, missing_llm_vars  # noqa: E402
from core.envfile import load_env  # noqa: E402


def stage(n: int, title: str) -> None:
    print(f"\n========== [{n}/4] {title} ==========", flush=True)
    report_stage(f"第 {n}/4 步：{title}")


def prepared(episode: str) -> bool:
    path = EPISODES_DIR / episode / EPISODE_FILE
    return path.exists() and is_prepared(load_episode(path))


def main() -> None:
    parser = argparse.ArgumentParser(description="一键生成：文案 → AI 准备 → 配音 → 出图 → 导出")
    parser.add_argument("episode", help="集数编号，例如 002")
    parser.add_argument("--script", help="文案 .md 路径（默认自动找 texts/ 里以集数编号开头的 .md）")
    parser.add_argument("--provider", help="生图平台：bailian 或 ark，默认读 .env 的 IMAGE_PROVIDER")
    parser.add_argument("--output", help="视频保存位置（.mp4），默认 out/<集数>.mp4；音频和封面放在同一个文件夹")
    parser.add_argument("--voice", help="还没准备过时用的配音音色")
    parser.add_argument("--rate", help="还没准备过时用的语速，如 -10%%（放慢时要写成 --rate=-10%%）")
    args = parser.parse_args()
    check_episode_id(args.episode)

    load_env(ROOT)
    started = time.time()
    episode = args.episode
    output = Path(args.output).resolve() if args.output else None

    # ---- 预检：在花钱之前，把能检查的都检查一遍
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise UserError("没有找到 ffmpeg，请先安装（winget install Gyan.FFmpeg）")
    node = rd.node_or_die()
    md_path = find_script(episode, args.script)
    if md_path is None or not md_path.exists():
        raise UserError(missing_script(episode))
    has_image = find_image(episode) is not None
    need_prepare = not has_image and not prepared(episode)
    if need_prepare and llm_settings() is None:
        raise UserError(f"第 {episode} 集还没有画面提示词，需要大模型来写：请在 .env 里填写 {'、'.join(missing_llm_vars())}。\n"
                           "  也可以自己在 episode.json 里填写 prompt 和 imageStyle，再运行这个命令。")
    if not has_image:
        gi.pick_provider(args.provider)

    stage(1, "AI 准备：读音、画面")
    if need_prepare:
        pp.prepare(episode, md_path, voice=args.voice, rate=args.rate)
    else:
        print("已经准备过了，跳过。想让大模型重新来一遍，运行 npm run ai -- " + episode + " --force")

    stage(2, "配音、字幕、时间线")
    build(episode, script=args.script, voice=args.voice, rate=args.rate, verbose=False)

    stage(3, "出图")
    image = {"done": False, "spent": 0.0, "fixed": False}
    if has_image:
        print("已经有画面了，跳过")
    else:
        image = gi.run(episode, provider_name=args.provider, rebuild=False)

    stage(4, "导出视频、音频和封面")
    result = rd.export(episode, output, node, args.script)

    video = result["video"]
    print("\n========== 完成 ==========")
    print(f"视频：{rel(video)}（{video.stat().st_size / 1024 / 1024:.0f} MB，{clock(result['duration'])}）")
    print(f"纯音频：{rel(result['audio'])}")
    print(f"封面：{'、'.join(rel(p) for p in result['covers'])}")
    print(f"用时：{(time.time() - started) / 60:.1f} 分钟")
    if image["done"]:
        print("本次出图：1 张" + (f"，约 {image['spent']:.2f} 元（参考值，以平台账单为准）" if image["spent"] else ""))
    if image["fixed"]:
        print("画面提示词被大模型改写后才通过审核，新提示词已写回 episode.json")


if __name__ == "__main__":
    run_cli(main)
