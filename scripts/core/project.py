"""项目和数据目录的位置、各集文件的命名，以及 config/defaults.json 里的共享配置。"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .cli import UserError
from .envfile import read_env

ROOT = Path(__file__).resolve().parent.parent.parent


def data_dir() -> Path:
    """放文案、各集素材和成片的文件夹：.env 里的 DATA_DIR（系统环境变量里有值时优先），
    没设置就是项目文件夹。里面的结构和项目文件夹一样：texts/、public/episodes/、out/。"""
    value = (os.environ.get("DATA_DIR") or "").strip() or read_env(ROOT).get("DATA_DIR", "")
    if not value:
        return ROOT
    return Path(os.path.abspath(ROOT / os.path.expandvars(os.path.expanduser(value))))


DATA_DIR = data_dir()
SCRIPTS_DIR = DATA_DIR / "texts"

# timeline.json 里的图片、配音路径（episodes/<集数>/…）都相对这个文件夹，它也是 Remotion 预览时的 public 文件夹
ASSET_DIR = DATA_DIR / "public"
EPISODES_DIR = ASSET_DIR / "episodes"
OUT_DIR = DATA_DIR / "out"
REGISTRY = ROOT / "src" / "episodes.json"

EPISODE_FILE = "episode.json"
AUDIO_FILE = "audio.m4a"
IMAGE_STEM = "image"  # 画面图片：public/episodes/<集数>/image.jpg（也可以是 png、webp）
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
EPISODE_RE = re.compile(r"[A-Za-z0-9-]+")

# 两边共用的默认值（成片尺寸、音色、停顿、氛围声、字幕、封面、出图尺寸等）都在 config/defaults.json，网页和视频模板也读它
CONFIG = json.loads((ROOT / "config" / "defaults.json").read_text(encoding="utf-8"))
SIZE = (CONFIG["video"]["width"], CONFIG["video"]["height"])
FPS = CONFIG["video"]["fps"]  # 画面是静止的，帧率只影响字幕淡入是否顺滑
COVERS = CONFIG["covers"]  # 9:16 封面，文件名是 <集数>-<id>.jpg，Remotion 里是 ep<集数>-<id>
REMOTION_CLI = ROOT / "node_modules" / "@remotion" / "cli" / "remotion-cli.js"


def check_episode_id(episode: str) -> str:
    if not EPISODE_RE.fullmatch(episode):
        raise UserError("集数编号只能包含字母、数字和 -（例如 001）")
    return episode


def rel(p: Path) -> str:
    try:
        return str(p.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(p)
