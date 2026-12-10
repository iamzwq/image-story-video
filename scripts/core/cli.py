"""命令行脚本共用的入口、出错处理和给网页任务面板的进度。"""
from __future__ import annotations

import os
import sys
from collections.abc import Callable

# 网页后台运行脚本时设置 JOB_PROGRESS=1（web/backend/jobs.py）：脚本另外打印 ::stage、::progress 开头的行，
# 后台把它们变成任务的进度，不显示在日志里。在终端里运行时不打印这些行
REPORT_PROGRESS = os.environ.get("JOB_PROGRESS") == "1"


def report_stage(title: str) -> None:
    """分几步的任务（如一键生成）开始了新的一步；之前的进度清空。"""
    if REPORT_PROGRESS:
        print(f"::stage {title}", flush=True)


def report_progress(label: str, done: int, total: int) -> None:
    """一步里的进度，如合成配音 10/40、编码视频 45/100。"""
    if REPORT_PROGRESS:
        print(f"::progress {done} {total} {label}", flush=True)


class UserError(Exception):
    """用户能自己解决的问题（缺文件、格式不对、没装工具等），消息直接给用户看。
    命令行由 run_cli 打印成「错误：……」并退出，网页后台转成 HTTP 400。"""


def fix_stdio() -> None:
    """Windows 控制台编码容错：遇到无法显示的字符用替代符而不是直接崩溃。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def run_cli(main: Callable[[], None]) -> None:
    """命令行入口。出错时打印的「错误：」开头的那段，网页的任务日志靠它找出失败原因。"""
    fix_stdio()
    try:
        main()
    except UserError as err:
        sys.stdout.flush()
        print(f"错误：{err}", file=sys.stderr)
        sys.exit(1)


def clock(t: float) -> str:
    t = int(round(t))
    return f"{t // 3600} 小时 {t // 60 % 60} 分 {t % 60} 秒" if t >= 3600 else f"{t // 60} 分 {t % 60} 秒"
