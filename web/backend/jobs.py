"""后台任务：在子进程里运行 scripts/ 里的命令，一次一个，其余排队；网页按行读取它们的输出。"""
from __future__ import annotations

import contextlib
import itertools
import os
import queue
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from core.project import DATA_DIR, ROOT

from .errors import HttpError

UV = shutil.which("uv")
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
# 脚本给任务面板的进度行（见 core.cli.report_stage、report_progress），不显示在日志里
STAGE_RE = re.compile(r"::stage (.+)")
PROGRESS_RE = re.compile(r"::progress (\d+) (\d+) (.*)")
MAX_LOG_LINES = 4000
BUSY = "这一集正在运行任务，等任务结束后再试"


@dataclass(frozen=True)
class Command:
    display: str  # 日志里显示的命令
    argv: list[str]  # 实际运行的参数


@dataclass
class Job:
    id: str
    seq: int
    episode: str
    kind: str
    title: str
    command: Command
    status: str = "queued"  # queued running done failed cancelled
    created: float = field(default_factory=time.time)
    started: float | None = None
    finished: float | None = None
    lines: list[str] = field(default_factory=list)
    dropped: int = 0  # 日志太长时从开头丢掉的行数
    error: str = ""
    stage: str = ""  # 一键生成这样分几步的任务，现在在第几步
    progress: dict | None = None  # {"label": "合成配音", "done": 10, "total": 40}
    proc: subprocess.Popen | None = None
    cancelled: bool = False


def child_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", NO_COLOR="1", FORCE_COLOR="0",
               JOB_PROGRESS="1")
    # 脚本和网页用同一个数据目录：运行中改了 .env 里的 DATA_DIR，也要等网页重启后一起换
    env["DATA_DIR"] = str(DATA_DIR)
    return env


def kill_tree(proc: subprocess.Popen) -> None:
    """结束任务的进程和它启动的子进程（uv → python、node → 浏览器）。"""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGTERM)


def error_summary(lines: list[str]) -> str:
    """从日志里找出失败原因：脚本报错时打印的「错误：」那一段，没有就找最后一行提到失败的。"""
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].startswith("错误："):
            block = [lines[i].removeprefix("错误：")]
            for extra in lines[i + 1:]:
                if not extra.startswith((" ", "\t")) or not extra.strip():
                    break
                block.append(extra.strip())
            return "\n".join(block)
    useful = [s.strip() for s in lines if s.strip() and not s.startswith(("$ ", "（退出码"))]
    for line in reversed(useful):
        if "失败" in line or "Error" in line:
            return line
    return useful[-1] if useful else "任务没有成功"


class JobQueue:
    """后台任务一次只运行一个（各个脚本会改同一批文件），其余排队。"""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.jobs: dict[str, Job] = {}
        self.pending: queue.Queue[Job] = queue.Queue()
        self.counter = itertools.count()
        self.env = child_env()
        threading.Thread(target=self._worker, name="jobs", daemon=True).start()

    def _active(self, episode: str) -> Job | None:
        return next((j for j in self.jobs.values() if j.episode == episode and j.status in ("queued", "running")), None)

    def active(self, episode: str) -> Job | None:
        with self.lock:
            return self._active(episode)

    def latest(self, episode: str) -> Job | None:
        with self.lock:
            return max((j for j in self.jobs.values() if j.episode == episode), key=lambda j: j.seq, default=None)

    def get(self, job_id: str) -> Job:
        with self.lock:
            job = self.jobs.get(job_id)
        if job is None:
            raise HttpError(404, "找不到这个任务（网页重启后，之前的任务记录不会保留）")
        return job

    def submit(self, episode: str, kind: str, title: str, command: Command) -> Job:
        with self.lock:
            if self._active(episode):
                raise HttpError(409, BUSY)
            job = Job(uuid.uuid4().hex[:12], next(self.counter), episode, kind, title, command)
            self.jobs[job.id] = job
            finished = [j for j in self.jobs.values() if j.status not in ("queued", "running")]
            for old in finished[:-50]:
                del self.jobs[old.id]
        self.pending.put(job)
        return job

    def public(self, job: Job, offset: int | None = None) -> dict:
        with self.lock:
            ahead = 0
            if job.status == "queued":
                ahead = sum(1 for j in self.jobs.values()
                            if j.status == "running" or (j.status == "queued" and j.seq < job.seq))
            data = {"id": job.id, "episode": job.episode, "kind": job.kind, "title": job.title, "status": job.status,
                    "created": job.created, "started": job.started, "finished": job.finished, "error": job.error,
                    "ahead": ahead, "lineCount": job.dropped + len(job.lines), "stage": job.stage,
                    "progress": job.progress}
            if offset is not None:
                data["lines"] = job.lines[max(0, offset - job.dropped):]
                data["offset"] = job.dropped + len(job.lines)
                data["truncated"] = offset < job.dropped
        return data

    def cancel(self, job_id: str) -> Job:
        job = self.get(job_id)
        with self.lock:
            if job.status not in ("queued", "running"):
                return job
            job.cancelled = True
            if job.status == "queued":
                job.status, job.finished = "cancelled", time.time()
            proc = job.proc
        if proc:
            kill_tree(proc)
        self._log(job, "已取消")
        return job

    def shutdown(self) -> None:
        with self.lock:
            procs = [j.proc for j in self.jobs.values() if j.proc]
        for proc in procs:
            kill_tree(proc)

    def _log(self, job: Job, text: str) -> None:
        text = ANSI_RE.sub("", text).rstrip()
        stage, progress = STAGE_RE.fullmatch(text), PROGRESS_RE.fullmatch(text)
        with self.lock:
            if stage:
                job.stage, job.progress = stage[1], None
            elif progress:
                job.progress = {"label": progress[3], "done": int(progress[1]), "total": int(progress[2])}
            else:
                job.lines.append(text)
                if len(job.lines) > MAX_LOG_LINES:
                    cut = len(job.lines) - MAX_LOG_LINES
                    del job.lines[:cut]
                    job.dropped += cut

    def _worker(self) -> None:
        while True:
            job = self.pending.get()
            with self.lock:
                if job.status != "queued":  # 排队时被取消了
                    continue
                job.status, job.started = "running", time.time()
            try:
                ok = self._run(job)
            except Exception as err:  # 任务线程不能因为意外错误退出，否则后面的任务都不会运行
                self._log(job, f"错误：{type(err).__name__}: {err}")
                ok = False
            with self.lock:
                job.finished = time.time()
                job.proc = None
                if job.cancelled:
                    job.status = "cancelled"
                elif ok:
                    job.status = "done"
                else:
                    job.status = "failed"
                    job.error = error_summary(job.lines)

    def _run(self, job: Job) -> bool:
        if job.cancelled:
            return False
        self._log(job, f"$ {job.command.display}")
        try:
            proc = subprocess.Popen(
                job.command.argv, cwd=ROOT, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                **({} if os.name == "nt" else {"start_new_session": True}),
            )
        except OSError as err:
            self._log(job, f"错误：没能启动 {Path(job.command.argv[0]).name}：{err}")
            return False
        with self.lock:
            job.proc = proc
        if job.cancelled:
            kill_tree(proc)
        assert proc.stdout is not None
        stdout = proc.stdout

        def drain() -> None:
            with contextlib.suppress(OSError, ValueError):
                for line in stdout:  # 进度条用 \r 刷新的行也会按行读出来
                    self._log(job, line)

        # 独立线程读输出：主进程退出后即便孙进程残留占着管道，也最多等 3 秒就释放，避免永久卡死整个任务队列
        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        code = proc.wait()
        reader.join(timeout=3.0)
        if reader.is_alive():
            kill_tree(proc)
        with contextlib.suppress(OSError):
            stdout.close()
        if code != 0 and not job.cancelled:
            self._log(job, f"（退出码 {code}）")
        return code == 0


jobs = JobQueue()


def py(script: str, *args: str) -> Command:
    """用 uv 运行 scripts/ 里的一个脚本。"""
    return Command(f"uv run scripts/{script} {' '.join(args)}".rstrip(), [UV or "uv", "run", f"scripts/{script}", *args])
