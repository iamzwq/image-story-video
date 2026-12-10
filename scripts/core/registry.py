"""src/episodes.json：Remotion 里列出哪几集（预览 ep<集数>、背景和封面都按它生成）。"""
from __future__ import annotations

import json

from .fsutil import read_json, write_json
from .project import EPISODE_RE, EPISODES_DIR, REGISTRY


def read_registry() -> list[dict]:
    try:
        reg = json.loads(REGISTRY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in reg if isinstance(e, dict) and isinstance(e.get("id"), str)] if isinstance(reg, list) else []


def write_registry(reg: list[dict]) -> None:
    reg = sorted(reg, key=lambda e: e["id"])
    if reg == read_registry():
        return  # 没变就不写，免得开着的预览无故刷新
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    write_json(REGISTRY, reg)


def register(episode: str, title: str) -> None:
    """把这一集登记到 src/episodes.json，Remotion 里才有 ep<集数>（预览）、背景和封面。"""
    write_registry([e for e in read_registry() if e["id"] != episode] + [{"id": episode, "title": title}])


def sync_registry() -> None:
    """按数据目录里各集的 timeline.json 重新登记：换了数据目录后，预览里列出的就是这个目录里的集。
    以前长卷版本留下的旧时间线（version 1）不登记。"""
    reg = []
    if EPISODES_DIR.is_dir():
        for d in EPISODES_DIR.iterdir():
            timeline = d / "timeline.json"
            if not EPISODE_RE.fullmatch(d.name) or not timeline.is_file():
                continue
            data = read_json(timeline)
            if data.get("version") == 2:
                reg.append({"id": d.name, "title": str(data.get("title") or "")})
    write_registry(reg)
