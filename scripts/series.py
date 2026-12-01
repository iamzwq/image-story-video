# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2"]
# ///
"""系列角色库：同一个系列的视频共用画风和角色库，人物跨集长得一样。

    npm run series              列出所有系列
    npm run series -- 中国历史    查看系列「中国历史」的画风和角色库

每个系列是 public/series/<系列名>/ 这个文件夹：series.json 里是系列的画风（imageStyle）和角色库（cast），
cast/ 里是角色库的定妆图。写分镜时加 --series <系列名>（网页上在「系列」里选），这一集就属于这个系列：
- 画风用系列的（还没有这个系列时自动新建，画风用第一集的）。
- 写分镜时，库里名字在当前文案中出现过的人物会交给大模型直接沿用。
- 出图时，库里已有定妆图的角色直接复用，不重画；新角色画完定妆图后自动存进角色库（只增不覆）。
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_episode as be  # noqa: E402

SERIES_DIR = be.ASSET_DIR / "series"
SERIES_FILE = "series.json"
NAME_MAX = 20
BAD_NAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


@dataclass
class Series:
    name: str
    style: str  # 系列的画风，加入这个系列的视频写分镜时都用它
    cast: dict[str, str]  # 角色库：角色名 → 外貌设定（和 storyboard.json 的 cast 格式一样）

    @property
    def folder(self) -> Path:
        return SERIES_DIR / self.name

    @property
    def sheet_dir(self) -> Path:
        return self.folder / be.CAST_DIR

    def sheet(self, name: str) -> Path | None:
        return be.find_cast_image(self.sheet_dir, name)

    def manifest(self) -> dict:
        """定妆图的生成记录：角色名 → {"file", "episode", "time", …}"""
        return be.read_json(self.sheet_dir / "_generated.json")


def name_error(name: str) -> str | None:
    """系列名也是文件夹名，不能用时返回原因。"""
    if not name.strip():
        return "系列名不能是空的"
    if len(name) > NAME_MAX:
        return f"系列名太长了（最多 {NAME_MAX} 个字）"
    if BAD_NAME_RE.search(name) or name != name.strip(" .") or name.startswith("."):
        return '系列名会用作文件夹名，不能有 \\ / : * ? " < > | 这些符号，也不能以点开头、以点或空格结尾'
    if name.split(".")[0].strip().upper() in RESERVED_NAMES:
        return f"「{name}」不能用作文件夹名，换一个系列名"
    return None


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def parse(name: str, data) -> Series:
    """检查 series.json 的内容；格式不对时 be.die。兼容旧格式里的 {"look": "..."} 对象。"""
    where = be.rel(SERIES_DIR / name / SERIES_FILE)
    style, cast = (data.get("imageStyle") or "", data.get("cast") or {}) if isinstance(data, dict) else (None, None)
    if not isinstance(style, str) or not isinstance(cast, dict):
        be.die(f'{where} 的格式不对，应该是 {{"imageStyle": "画风", "cast": {{"角色名": "外貌设定"}}}}')
    looks: dict[str, str] = {}
    stems: dict[str, str] = {}
    for char_name, entry in cast.items():
        look = entry.get("look") if isinstance(entry, dict) else entry
        if not (isinstance(char_name, str) and char_name.strip() and isinstance(look, str) and look.strip()):
            be.die(f'{where} 里「{char_name}」的格式不对，应该是 {{"角色名": "外貌设定"}}')
        other = stems.setdefault(be.cast_filename(char_name), char_name)
        if other != char_name:
            be.die(f"{where} 里「{char_name}」和「{other}」去掉空格、符号后相同，定妆图会重名，请改掉一个")
        looks[char_name] = look.strip()
    return Series(name, style, looks)


def load(name: str) -> Series | None:
    """读系列的画风和角色库；还没有这个系列时返回 None。"""
    error = name_error(name)
    if error:
        be.die(error)
    path = SERIES_DIR / name / SERIES_FILE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as err:
        be.die(f"{be.rel(path)} 格式有误（第 {err.lineno} 行第 {err.colno} 列）：{err.msg}")
    return parse(name, data)


def save(series: Series) -> None:
    series.folder.mkdir(parents=True, exist_ok=True)
    path = series.folder / SERIES_FILE
    tmp = path.with_name(f".{SERIES_FILE}.tmp")
    be.write_json(tmp, {"imageStyle": series.style, "cast": series.cast})
    tmp.replace(path)


def all_names() -> list[str]:
    if not SERIES_DIR.is_dir():
        return []
    return sorted(p.name for p in SERIES_DIR.iterdir() if (p / SERIES_FILE).is_file() and not name_error(p.name))


def of_storyboard(sb: dict) -> Series | None:
    """分镜所属系列的角色库；不属于系列时为 None。系列文件夹被删掉了时提醒一下，当作不属于系列。"""
    name = str(sb.get("series") or "").strip()
    if not name:
        return None
    series = load(name)
    if series is None:
        print(f"注意：这一集属于系列「{name}」，但是没找到 {be.rel(SERIES_DIR / name / SERIES_FILE)}，这次不用角色库")
    return series


def copy_image(src: Path, folder: Path, stem: str) -> Path:
    """把图片复制成 folder/stem.扩展名，同名的其他格式的旧图删掉。"""
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{stem}{src.suffix.lower()}"
    tmp = folder / f".{stem}.copy.tmp"
    shutil.copyfile(src, tmp)
    for ext in be.IMAGE_EXTS:
        for old in (folder / f"{stem}{ext}", folder / f"{stem}{ext.upper()}"):
            if old != dest and old.exists():
                old.unlink()
    tmp.replace(dest)
    return dest


def copy_to_episode(series: Series, name: str, sheet_dir: Path, look: str, style: str) -> Path:
    """把角色库里的定妆图复制进一集的 images/cast/。"""
    src = series.sheet(name)
    if src is None:
        raise FileNotFoundError(f"角色库里没有 {name} 的定妆图")
    dest = copy_image(src, sheet_dir, be.cast_filename(name))
    record = series.manifest().get(name)
    record = record if isinstance(record, dict) else {}
    path = sheet_dir / "_generated.json"
    made = be.read_json(path)
    made[name] = {**{k: record[k] for k in ("provider", "model") if k in record}, "file": dest.name, "look": look,
                  "style": style, "series": series.name, "time": record.get("time") or now()}
    be.write_json(path, made)
    return dest


def record_sheets(series: Series, episode: str, cast: dict[str, str], drawn: list[tuple[str, Path, dict]]) -> list[str]:
    """出图画完定妆图后自动沉淀进角色库（只增不覆）：库里已有的角色保持不动，还没有的存进去。"""
    if not drawn:
        return []
    current = load(series.name) or series
    made = current.manifest()
    stems = {be.cast_filename(n): n for n in current.cast}
    saved: list[str] = []
    for name, src, meta in drawn:
        look = str(cast.get(name) or "").strip()
        if not look or not src.is_file():
            continue
        if name in current.cast and current.sheet(name):
            continue  # 库里已经有定妆图，不覆盖
        stem = be.cast_filename(name)
        other = stems.get(stem)
        if other and other != name:
            print(f"注意：角色库里已有「{other}」，和「{name}」定妆图重名，跳过自动入库")
            continue
        if name not in current.cast:
            current.cast[name] = look
            stems[stem] = name
        dest = copy_image(src, current.sheet_dir, stem)
        made[name] = {**meta, "file": dest.name, "episode": episode, "time": now()}
        saved.append(name)
    if saved:
        save(current)
        be.write_json(current.sheet_dir / "_generated.json", made)
    return saved


def remove_cast(series: Series, names: list[str]) -> None:
    """从角色库里删掉这些角色，连同定妆图和生成记录（不会自动保存 series.json）。"""
    made = series.manifest()
    for n in names:
        series.cast.pop(n, None)
        made.pop(n, None)
        sheet = series.sheet(n)
        if sheet:
            sheet.unlink()
    if series.sheet_dir.is_dir():
        be.write_json(series.sheet_dir / "_generated.json", made)


def show(series: Series) -> None:
    print(f"系列「{series.name}」（{be.rel(series.folder)}）")
    print(f"画风：{series.style or '还没有（加入这个系列的第一集写分镜时定下来）'}")
    if not series.cast:
        print("角色库是空的：这个系列的视频出图时，新角色的定妆图会自动存进来")
        return
    print(f"角色库：{len(series.cast)} 个角色")
    for name, look in series.cast.items():
        missing = "" if series.sheet(name) else "（还没有定妆图）"
        print(f"  · {name}{missing}")
        print(f"    {look}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="系列角色库：同一个系列的视频共用画风和角色库")
    parser.add_argument("series", nargs="?", help="系列名；不写就列出所有系列")
    args = parser.parse_args()
    if not args.series:
        names = all_names()
        if not names:
            print("还没有系列。写分镜时加 --series 系列名（例如 npm run storyboard -- 004 --series 中国历史）就会自动新建")
        for n in names:
            s = load(n)
            print(f"{n}：{len(s.cast)} 个角色"
                  f"{'' if s.style.strip() else '，还没有画风'}（{be.rel(s.folder)}）")
        return
    name = args.series.strip()
    error = name_error(name)
    if error:
        be.die(error)
    series = load(name)
    if series is None:
        be.die(f"还没有系列「{name}」：写分镜时加 --series {name} 就会自动新建")
    show(series)


if __name__ == "__main__":
    main()
