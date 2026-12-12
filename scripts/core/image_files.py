"""每集的画面图片：找图片文件、读宽高，记下图里有没有画着标题。"""
from __future__ import annotations

import subprocess
from pathlib import Path

from .fsutil import read_json, write_json
from .project import ASSET_DIR, EPISODES_DIR, IMAGE_EXTS, IMAGE_STEM


def find_image(episode: str) -> str | None:
    """这一集的画面图片，返回相对 public/ 的路径。"""
    folder = EPISODES_DIR / episode
    for ext in IMAGE_EXTS:
        for name in (IMAGE_STEM + ext, IMAGE_STEM + ext.upper()):
            if (folder / name).is_file():
                return f"episodes/{episode}/{name}"
    return None


def image_meta_path(episode: str) -> Path:
    """记下画面是按什么画的（主要是有没有把标题画进去）：自己换了图片以后就作废。"""
    return EPISODES_DIR / episode / "image.json"


def write_image_meta(episode: str, image: Path, title: str) -> None:
    st = image.stat()
    write_json(image_meta_path(episode), {"file": image.name, "size": st.st_size, "mtime": st.st_mtime_ns,
                                          "posterTitle": title})


def image_title(episode: str, image: str | None) -> str:
    """画面图片里画着的标题；不是程序画的图（或者后来换过）就当没有，视频播放背景由程序叠标题。"""
    if not image:
        return ""
    meta = read_json(image_meta_path(episode))
    try:
        st = (ASSET_DIR / image).stat()
    except OSError:
        return ""
    if meta.get("file") != Path(image).name or meta.get("size") != st.st_size or meta.get("mtime") != st.st_mtime_ns:
        return ""
    return str(meta.get("posterTitle") or "")


def header_size(path: Path) -> tuple[int, int] | None:
    """从文件头读图片宽高，支持 PNG、JPEG、WebP；读不出来返回 None。"""
    with open(path, "rb") as f:
        head = f.read(30)
        if head.startswith(b"\x89PNG\r\n\x1a\n") and head[12:16] == b"IHDR":
            return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP" and len(head) == 30:
            kind = head[12:16]
            if kind == b"VP8X":
                return int.from_bytes(head[24:27], "little") + 1, int.from_bytes(head[27:30], "little") + 1
            if kind == b"VP8 ":
                return int.from_bytes(head[26:28], "little") & 0x3FFF, int.from_bytes(head[28:30], "little") & 0x3FFF
            if kind == b"VP8L":
                bits = int.from_bytes(head[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            return None
        if not head.startswith(b"\xff\xd8"):
            return None
        f.seek(2)
        while True:  # 逐个跳过 JPEG 的段，直到 SOF 段（里面记着宽高）
            marker = f.read(2)
            if len(marker) < 2 or marker[0] != 0xFF:
                return None
            code = marker[1]
            if code in (0xD9, 0xDA):  # 到了图像结尾或压缩数据，还没见到 SOF
                return None
            if code == 0xFF or code == 0x01 or 0xD0 <= code <= 0xD8:  # 填充字节和没有长度的标记
                if code == 0xFF:
                    f.seek(-1, 1)
                continue
            length = int.from_bytes(f.read(2), "big")
            if 0xC0 <= code <= 0xCF and code not in (0xC4, 0xC8, 0xCC):
                sof = f.read(5)
                return (int.from_bytes(sof[3:5], "big"), int.from_bytes(sof[1:3], "big")) if len(sof) == 5 else None
            if length < 2:
                return None
            f.seek(length - 2, 1)


def probe_size(path: Path) -> tuple[int, int] | None:
    try:
        size = header_size(path)
        if size and min(size) > 0:
            return size
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
             "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        w, h = (int(x) for x in out.split(",")[:2])
        return w, h
    except Exception:
        return None
