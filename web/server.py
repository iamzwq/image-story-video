# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2"]
# ///
"""网页版：在浏览器里新建视频、让 AI 准备读音和画面、出图、预览和导出，设置页填写大模型和生图平台的 API Key。

    npm run web                    构建网页并启动，然后在浏览器里打开 http://127.0.0.1:3100
    npm run web -- --port 3200     换一个端口
    npm run web -- --no-open       不自动打开浏览器

网页是给现有脚本加的界面：AI 准备、配音、出图、导出都在后台运行 scripts/ 里的同一套命令（一次运行一个，其余排队），
设置页的内容保存在项目根目录的 .env。网页没有登录，默认只允许本机访问。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

# 网页后台和命令行脚本共用 scripts/core 里的代码；web/backend 和这个文件在同一个文件夹，直接就能导入
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from backend.actions import NODE, queue_job, start_job  # noqa: E402
from backend.episodes import (  # noqa: E402
    check_episode, detail, episode_dir, episode_from_options, episode_summaries, next_episode_id, summary,
    validate_episode, write_script,
)
from backend.errors import HttpError  # noqa: E402
from backend.httpd import DIST_DIR, LOCAL_HOSTS, Binary, Handler, Request, Server, route  # noqa: E402
from backend.jobs import BUSY, UV, jobs  # noqa: E402
from backend.settings import effective_settings, get_settings, has_ffmpeg, readiness, save_settings, test_llm  # noqa: E402
from backend.voice_sample import voice_sample  # noqa: E402
from core.cli import UserError, run_cli  # noqa: E402
from core.episode_json import DEFAULT_RATE  # noqa: E402
from core.fsutil import write_json  # noqa: E402
from core.project import DATA_DIR, EPISODE_FILE, OUT_DIR, REMOTION_CLI, ROOT  # noqa: E402
from core.script_text import find_script  # noqa: E402


def int_option(value, low: int, high: int, name: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise HttpError(400, f"{name}要填整数") from None
    if not low <= number <= high:
        raise HttpError(400, f"{name}要在 {low} 到 {high} 之间")
    return number


@route("GET", r"/api/settings")
def api_settings(req: Request) -> dict:
    return get_settings()


@route("PUT", r"/api/settings")
def api_save_settings(req: Request) -> dict:
    save_settings(req.body.get("values"))
    return get_settings()


@route("POST", r"/api/settings/test-llm")
def api_test_llm(req: Request) -> dict:
    return test_llm(req.body)


@route("GET", r"/api/voice-sample")
def api_voice_sample(req: Request) -> Binary:
    return Binary(voice_sample(req.query.get("voice", ""), req.query.get("rate", DEFAULT_RATE)), "audio/mpeg")


@route("GET", r"/api/episodes")
def api_episodes(req: Request) -> dict:
    return {"episodes": episode_summaries(), "ready": readiness(effective_settings())}


CREATE_LOCK = threading.Lock()


@route("POST", r"/api/episodes")
def api_create_episode(req: Request) -> dict:
    data = episode_from_options(req.body.get("options") or {})  # 先检查，格式不对就不新建
    with CREATE_LOCK:
        ep = next_episode_id()
        write_script(ep, req.body, None)
        episode_dir(ep).mkdir(parents=True, exist_ok=True)
        write_json(episode_dir(ep) / EPISODE_FILE, data)
    return summary(ep)


@route("GET", r"/api/episodes/([A-Za-z0-9-]+)")
def api_episode(req: Request, ep: str) -> dict:
    return detail(ep)


@route("PUT", r"/api/episodes/([A-Za-z0-9-]+)/script")
def api_save_script(req: Request, ep: str) -> dict:
    """保存文案；已经有 episode.json 时接着在后台重新配音（只合成改过的句子）。"""
    check_episode(ep)
    if jobs.active(ep):
        raise HttpError(409, BUSY)
    write_script(ep, req.body, find_script(ep, None))
    if (episode_dir(ep) / EPISODE_FILE).exists():
        queue_job(ep, "voice")
    return detail(ep)


@route("PUT", r"/api/episodes/([A-Za-z0-9-]+)/episode")
def api_save_episode(req: Request, ep: str) -> dict:
    """保存网页上改过的设置（episode.json），然后在后台更新配音、字幕和时间线（没改声音时几秒就好）。"""
    check_episode(ep)
    path = episode_dir(ep) / EPISODE_FILE
    data = req.body.get("episode")
    validate_episode(data)
    if jobs.active(ep):
        raise HttpError(409, BUSY)
    if path.exists():
        shutil.copyfile(path, path.with_name("episode.bak.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, data)
    return {"job": jobs.public(queue_job(ep, "voice"))}


@route("POST", r"/api/episodes/([A-Za-z0-9-]+)/jobs")
def api_start_job(req: Request, ep: str) -> dict:
    return start_job(ep, req.body)


@route("GET", r"/api/jobs/([0-9a-f]+)")
def api_job(req: Request, job_id: str) -> dict:
    return jobs.public(jobs.get(job_id), int_option(req.query.get("offset", 0), 0, 10**9, "offset"))


@route("POST", r"/api/jobs/([0-9a-f]+)/cancel")
def api_cancel_job(req: Request, job_id: str) -> dict:
    return jobs.public(jobs.cancel(job_id))


@route("POST", r"/api/episodes/([A-Za-z0-9-]+)/reveal")
def api_reveal(req: Request, ep: str) -> dict:
    """在资源管理器（访达）里打开 out/ 并选中这一集的成片。窗口开在运行后台的这台电脑上。"""
    check_episode(ep)
    reveal(OUT_DIR / f"{ep}.mp4")
    return {"ok": True}


def reveal(path: Path) -> None:
    if not path.is_file():
        raise HttpError(404, "还没有导出视频")
    try:
        if sys.platform == "win32":
            # explorer 的 /select, 把英文逗号当参数分隔符；路径含逗号时退回直接打开所在文件夹
            if "," in str(path):
                os.startfile(str(path.parent))
            else:
                # explorer 要求 /select, 后面紧跟带引号的路径，用列表传参会把整段加上引号导致选不中
                subprocess.Popen(f'explorer /select,"{path}"')
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path.parent)])
    except OSError as err:
        raise HttpError(500, f"打不开文件夹：{err}") from err


def main() -> None:
    parser = argparse.ArgumentParser(description="网页版：在浏览器里点一点做视频")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认只允许本机访问")
    parser.add_argument("--port", type=int, default=3100, help="端口，默认 3100")
    parser.add_argument("--no-open", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args()

    if not UV:
        print("注意：没有找到 uv，AI 准备、出图等任务都没法运行（winget install astral-sh.uv）")
    if not has_ffmpeg():
        print("注意：没有找到 ffmpeg，配音、出图和导出都没法运行（winget install Gyan.FFmpeg）")
    if not NODE or not REMOTION_CLI.exists():
        print("注意：没有找到 Node.js 或项目依赖，没法导出视频（先在项目文件夹里运行 npm install）")
    if not (DIST_DIR / "index.html").is_file():
        print("注意：网页还没有构建，请用 npm run web 启动（会先构建网页）")
    if DATA_DIR != ROOT:
        print(f"数据目录：{DATA_DIR}" + ("" if DATA_DIR.is_dir() else "（还不存在，新建视频时会自动创建）"))
    Server.local_only = args.host in LOCAL_HOSTS
    try:
        server = Server((args.host, args.port), Handler)
    except OSError as err:
        raise UserError(f"没能在端口 {args.port} 启动网页（{err.strerror or err}），可能被别的程序占用了。"
                           f"换一个端口试试：npm run web -- --port {args.port + 1}") from None
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::', '') else args.host}:{args.port}"
    print(f"网页已启动：{url}（按 Ctrl+C 停止）", flush=True)
    if not Server.local_only:
        print("注意：网页没有登录，能访问这台电脑的人都能打开它、用你的 API Key 花钱")
    if not args.no_open:
        threading.Timer(0.8, webbrowser.open, [url]).start()
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\n正在停止…")
    finally:
        jobs.shutdown()
        server.server_close()


if __name__ == "__main__":
    run_cli(main)
