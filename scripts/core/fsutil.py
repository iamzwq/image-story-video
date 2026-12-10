"""写文件：先写临时文件再原子替换，中途出错不会留下写了一半的文件。"""
from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def replace_file(src: Path, dest: Path, retries: int = 8) -> None:
    """原子替换目标文件；Windows 上遇到预览或杀毒短暂占用时退避重试。"""
    for attempt in range(retries):
        try:
            src.replace(dest)
            return
        except PermissionError:
            if attempt == retries - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


@contextmanager
def atomic_output(dest: Path) -> Iterator[Path]:
    """给出一个临时文件让调用的地方写，写完原子替换 dest；中途出错就删掉临时文件，dest 保持原样。
    临时文件和 dest 的扩展名相同，ffmpeg、Remotion 按扩展名判断输出格式。"""
    tmp = dest.with_name(f".{dest.stem}.{os.getpid()}.{threading.get_ident()}.tmp{dest.suffix}")
    try:
        yield tmp
        replace_file(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_json(path: Path, data) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def write_text(path: Path, text: str) -> None:
    with atomic_output(path) as tmp:
        tmp.write_text(text, encoding="utf-8")


def write_if_changed(path: Path, text: str) -> None:
    """内容没变就不写：网页靠修改时间判断成片是不是最新的，开着的预览也不会无故刷新。"""
    try:
        if path.read_text(encoding="utf-8") == text:
            return
    except OSError:
        pass
    write_text(path, text)


def read_json(path: Path) -> dict:
    """读辅助文件：没有或者读不出来时当作空的。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
