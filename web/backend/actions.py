"""网页上点的「AI 准备」「出图」「导出」等按钮：每种任务先检查能不能做，再交给后台任务。"""
from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass

from core.api_common import LLM_VARS
from core.episode_json import is_prepared
from core.image_files import find_image
from core.project import REMOTION_CLI
from core.script_text import find_script

from .episodes import check_episode, load_episode_settings
from .errors import HttpError
from .jobs import Command, Job, jobs, py
from .settings import choose_provider, effective_settings

NODE = shutil.which("node")


@dataclass(frozen=True)
class EpisodeState:
    """开始任务前检查用的这一集的情况，need_* 在条件不满足时抛出 HttpError 说明原因。"""
    ep: str
    settings: dict[str, str]
    has_script: bool
    has_image: bool
    prepared: bool  # 已经有画面提示词

    @classmethod
    def read(cls, ep: str) -> EpisodeState:
        data, _ = load_episode_settings(ep)
        return cls(ep, effective_settings(), find_script(ep, None) is not None, find_image(ep) is not None,
                   bool(data and is_prepared(data)))

    def need_script(self) -> None:
        if not self.has_script:
            raise HttpError(400, "还没有文案")

    def need_llm(self) -> None:
        if not all(self.settings.get(k) for k in LLM_VARS):
            raise HttpError(400, "还没有填写大模型设置，请先到「设置」里填写", "settings")

    def need_node(self) -> None:
        if not NODE or not REMOTION_CLI.exists():
            raise HttpError(400, "没有找到 Node.js 或项目依赖，请先在项目文件夹里运行 npm install")

    def provider_args(self) -> list[str]:
        """出图要用的平台（按设置选，选不出来时说明原因）。"""
        return ["--provider", choose_provider(self.settings).key]


def plan_prepare(s: EpisodeState) -> tuple[str, Command]:
    s.need_script()
    s.need_llm()
    return "AI 准备：读音和画面", py("prepare.py", s.ep, "--force")


def plan_design(s: EpisodeState) -> tuple[str, Command]:
    s.need_script()
    s.need_llm()
    return "AI 重新设计画面", py("prepare.py", s.ep, "--cover")


def plan_voice(s: EpisodeState) -> tuple[str, Command]:
    s.need_script()
    return "更新配音和时间线", py("build_episode.py", s.ep)


def plan_image(s: EpisodeState) -> tuple[str, Command]:
    if not s.prepared:
        raise HttpError(400, "还没有画面提示词，先让 AI 准备，或者自己填写")
    if s.has_image:
        return "重画画面", py("gen_image.py", s.ep, *s.provider_args(), "--force")
    return "出图", py("gen_image.py", s.ep, *s.provider_args())


def plan_render(s: EpisodeState) -> tuple[str, Command]:
    s.need_node()
    s.need_script()
    if not s.has_image:
        raise HttpError(400, "还没有画面，先出图再导出")
    return "导出视频、音频和封面", py("render.py", s.ep)


def plan_make(s: EpisodeState) -> tuple[str, Command]:
    """一键生成：已经做好的步骤会跳过，所以只检查还要做的步骤用得到的东西。"""
    s.need_node()
    s.need_script()
    if s.has_image:
        return "一键生成视频", py("make_video.py", s.ep)
    if not s.prepared:
        s.need_llm()
    return "一键生成视频", py("make_video.py", s.ep, *s.provider_args())


# 任务种类（网页的 web/src/api.ts 里的 JobKind）→ 检查条件、定下标题和要运行的命令
JOBS: dict[str, Callable[[EpisodeState], tuple[str, Command]]] = {
    "prepare": plan_prepare,
    "design": plan_design,
    "voice": plan_voice,
    "image": plan_image,
    "render": plan_render,
    "make": plan_make,
}


def queue_job(ep: str, kind: str) -> Job:
    plan = JOBS.get(kind)
    if plan is None:
        raise HttpError(400, f"不认识的任务：{kind}")
    title, command = plan(EpisodeState.read(ep))
    return jobs.submit(ep, kind, title, command)


def start_job(ep: str, body: dict) -> dict:
    """网页上点按钮开始的任务。"""
    check_episode(ep)
    kind = str(body.get("kind") or "")
    _, error = load_episode_settings(ep)
    if error and kind != "prepare":  # episode.json 坏了时，只能让 AI 重新准备
        raise HttpError(400, error)
    return jobs.public(queue_job(ep, kind))